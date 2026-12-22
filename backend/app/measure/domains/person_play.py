"""Member basic profiles, active streaks, and observed `sender.title` snapshot archive."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from app.domain.enums import (
    AvailabilityStatus,
    ElementType,
    EvidenceTier,
    MetricClass,
    MetricLayer,
)
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric

_TITLE_DISCLAIMER = (
    "群专属头衔（sender.title）由导出器按导出时刻观测回填，单次导出仅作为头衔观测快照档案，"
    "不推断授予日期或单次导出内的历史演变。"
)


def _compute_streaks(dates: set[date]) -> tuple[int, int]:
    """Return `(longest_streak_days, latest_streak_days)` for a set of active calendar dates."""
    if not dates:
        return 0, 0
    ordered = sorted(dates)
    longest = 1
    current = 1
    for i in range(1, len(ordered)):
        if ordered[i] == ordered[i - 1] + timedelta(days=1):
            current += 1
            if current > longest:
                longest = current
        else:
            current = 1
    return longest, current


@register_metric(
    metric_id="person.profiles",
    domain="person",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
    supports_personal=True,
)
def compute_person_profiles(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Per-member basic stats, active streaks, interactions, and title observation snapshot."""
    all_msgs = ctx.all_messages()
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="person.profiles",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    tz = ctx.tz
    member_meta = {str(m.member_key): m for m in ctx.members()}

    valid_cnt: Counter[str] = Counter()
    text_cnt: Counter[str] = Counter()
    char_sum: Counter[str] = Counter()
    img_cnt: Counter[str] = Counter()
    sticker_cnt: Counter[str] = Counter()
    face_cnt: Counter[str] = Counter()
    emoji_cnt: Counter[str] = Counter()
    night_cnt: Counter[str] = Counter()
    recall_cnt: Counter[str] = Counter()

    first_ts: dict[str, int] = {}
    last_ts: dict[str, int] = {}
    active_dates: dict[str, set[date]] = defaultdict(set)
    hourly_by_member: dict[str, list[int]] = defaultdict(lambda: [0] * 24)

    for m in all_msgs:
        if m.is_recalled:
            recall_cnt[str(m.member_key)] += 1

    time_parts = ctx.valid_time_parts()
    for m, (m_date, _wd, hr, _ym) in zip(valid, time_parts, strict=True):
        mk = str(m.member_key)
        valid_cnt[mk] += 1
        if m.has_analyzable_text:
            text_cnt[mk] += 1
        char_sum[mk] += m.char_count
        first_ts[mk] = min(first_ts.get(mk, m.ts_ms), m.ts_ms)
        last_ts[mk] = max(last_ts.get(mk, m.ts_ms), m.ts_ms)

        active_dates[mk].add(m_date)
        hourly_by_member[mk][hr] += 1
        if 0 <= hr <= 5:
            night_cnt[mk] += 1

        for e in m.elements:
            if e.elem_type == ElementType.IMAGE:
                img_cnt[mk] += 1
                if e.sub_type == "sticker":
                    sticker_cnt[mk] += 1
            elif e.elem_type in (ElementType.FACE, ElementType.MARKET_FACE):
                face_cnt[mk] += 1
        emoji_cnt[mk] += len(m.emojis)

    # Scoped interaction counts
    edges = ctx.interactions()
    sent_ix: Counter[str] = Counter()
    recv_ix: Counter[str] = Counter()
    for edge in edges:
        sent_ix[str(edge.from_member)] += 1
        recv_ix[str(edge.to_member)] += 1

    candidates: list[RankCandidate[dict[str, Any]]] = []
    for mk, cnt in valid_cnt.items():
        longest_streak, latest_streak = _compute_streaks(active_dates[mk])
        hours = hourly_by_member[mk]
        peak_hr = max(range(24), key=lambda h: (hours[h], -h))
        meta = member_meta.get(mk)
        f_date = datetime.fromtimestamp(first_ts[mk] / 1000.0, tz=tz).date()
        l_date = datetime.fromtimestamp(last_ts[mk] / 1000.0, tz=tz).date()
        span_days = (l_date - f_date).days + 1
        t_cnt = text_cnt[mk]

        candidates.append(
            RankCandidate(
                canonical_key=mk,
                primary_value=float(cnt),
                first_ts_ms=first_ts[mk],
                payload={
                    "member_key": mk,
                    "valid_message_count": cnt,
                    "analyzable_text_count": t_cnt,
                    "total_chars": char_sum[mk],
                    "avg_chars_per_valid": round(char_sum[mk] / cnt, 2),
                    "avg_chars_per_analyzable": round(char_sum[mk] / t_cnt, 2)
                    if t_cnt > 0
                    else 0.0,
                    "first_ts_ms": first_ts[mk],
                    "last_ts_ms": last_ts[mk],
                    "span_calendar_days": span_days,
                    "active_days": len(active_dates[mk]),
                    "longest_streak_days": longest_streak,
                    "latest_streak_days": latest_streak,
                    "image_count": img_cnt[mk],
                    "sticker_count": sticker_cnt[mk],
                    "face_count": face_cnt[mk],
                    "emoji_count": emoji_cnt[mk],
                    "recalled_count": recall_cnt[mk],
                    "interactions_sent": sent_ix[mk],
                    "interactions_recv": recv_ix[mk],
                    "peak_hour": peak_hr,
                    "night_share": round(night_cnt[mk] / cnt, 4),
                    "latest_title": meta.latest_title if meta is not None else None,
                    "is_bot_candidate": meta.is_bot_candidate if meta is not None else False,
                    "is_bot_confirmed": meta.is_bot_confirmed if meta is not None else False,
                },
            )
        )

    ranked = rank_candidates(candidates)
    profiles = [
        {"rank": item.rank, "is_tied": item.is_tied, **item.payload} for item in ranked.items
    ]

    title_holders = [
        {
            "member_key": p["member_key"],
            "latest_title": p["latest_title"],
            "valid_message_count": p["valid_message_count"],
            "active_days": p["active_days"],
        }
        for p in profiles
        if p["latest_title"]
    ]
    unique_titles = sorted({str(h["latest_title"]) for h in title_holders})

    return MetricResult(
        metric_id="person.profiles",
        availability=AvailabilityStatus.OK,
        data={
            "scope": ctx.filters.interaction_scope.value,
            "speaker_count": len(profiles),
            "profiles": profiles,
            "title_snapshot": {
                "holder_count": len(title_holders),
                "unique_title_count": len(unique_titles),
                "holders": title_holders,
                "disclaimer": _TITLE_DISCLAIMER,
            },
        },
        denominators={"valid_message_count": len(valid), "speaker_count": len(profiles)},
    )
