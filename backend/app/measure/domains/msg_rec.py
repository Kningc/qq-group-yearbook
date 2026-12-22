"""Message structure, dual average lengths, reply latency, and basic records L1 metrics."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from app.domain.enums import (
    AvailabilityStatus,
    ElementType,
    EvidenceTier,
    MetricClass,
    MetricLayer,
)
from app.domain.metrics import MetricResult
from app.measure.composition import classify_composition
from app.measure.context import FactMeasureContext
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric

_LATENCY_CAP_MS = 86_400_000  # 24 hours; older replies reported under necro_replies


def _percentile(sorted_vals: list[int], q: float) -> float:
    if not sorted_vals:
        return 0.0
    n = len(sorted_vals)
    pos = q * (n - 1)
    lo = int(pos)
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 1)


@register_metric(
    metric_id="msg.structure",
    domain="msg",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_msg_structure(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Three-way text counts, dual avg lengths, length buckets, punctuation, and recalls."""
    all_msgs = ctx.all_messages()
    valid = ctx.valid_messages()
    counts = ctx.counts()

    if not valid:
        return MetricResult(
            metric_id="msg.structure",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    time_parts = ctx.valid_time_parts()
    total_chars = 0
    buckets = {"short_1_10": 0, "medium_11_50": 0, "long_51_200": 0, "extra_long_201_plus": 0}
    long_post_count = 0
    short_msg_count = 0
    hour_char_sum = [0] * 24
    hour_text_cnt = [0] * 24
    punct_counts = {"question": 0, "exclamation": 0, "ellipsis": 0, "tilde": 0, "period": 0}
    composition: Counter[str] = Counter()

    for m, (_d, _wd, hr, _ym) in zip(valid, time_parts, strict=True):
        total_chars += m.char_count
        if m.has_analyzable_text:
            c = m.char_count
            if c <= 10:
                buckets["short_1_10"] += 1
            elif c <= 50:
                buckets["medium_11_50"] += 1
            elif c <= 200:
                buckets["long_51_200"] += 1
            else:
                buckets["extra_long_201_plus"] += 1
            if c >= 100:
                long_post_count += 1
            if c <= 5:
                short_msg_count += 1

            hour_char_sum[hr] += c
            hour_text_cnt[hr] += 1

            txt = m.clean_text
            punct_counts["question"] += txt.count("?") + txt.count("？")
            punct_counts["exclamation"] += txt.count("!") + txt.count("！")
            punct_counts["ellipsis"] += txt.count("…") + txt.count("...")
            punct_counts["tilde"] += txt.count("~") + txt.count("～")
            punct_counts["period"] += txt.count("。")

        composition[classify_composition(m)] += 1

    recalled_msgs = [m for m in all_msgs if m.is_recalled]
    recall_by_member: Counter[str] = Counter()
    recall_first_ts: dict[str, int] = {}
    for rm in recalled_msgs:
        mk = str(rm.member_key)
        recall_by_member[mk] += 1
        if mk not in recall_first_ts:
            recall_first_ts[mk] = rm.ts_ms

    ranked_recalls = rank_candidates(
        [
            RankCandidate(
                canonical_key=mk,
                primary_value=float(cnt),
                first_ts_ms=recall_first_ts[mk],
                payload={"member_key": mk, "count": cnt},
            )
            for mk, cnt in recall_by_member.items()
        ],
        top_n=10,
    )

    valid_cnt = len(valid)
    analyzable_cnt = counts.analyzable_text_message_count

    return MetricResult(
        metric_id="msg.structure",
        availability=AvailabilityStatus.OK,
        data={
            "valid_message_count": valid_cnt,
            "text_elem_message_count": counts.text_elem_message_count,
            "markdown_elem_message_count": counts.markdown_elem_message_count,
            "analyzable_text_message_count": analyzable_cnt,
            "total_chars": total_chars,
            "avg_chars_per_valid": round(total_chars / valid_cnt, 2),
            "avg_chars_per_analyzable_text": (
                round(total_chars / analyzable_cnt, 2) if analyzable_cnt > 0 else 0.0
            ),
            "length_buckets": buckets,
            "long_post_count": long_post_count,
            "short_msg_count": short_msg_count,
            "length_by_hour": [
                round(hour_char_sum[h] / hour_text_cnt[h], 2) if hour_text_cnt[h] > 0 else 0.0
                for h in range(24)
            ],
            "punctuation": punct_counts,
            "composition": dict(composition),
            "recalled_count": len(recalled_msgs),
            "system_count": sum(1 for m in all_msgs if m.is_system),
            "top_recallers": [
                {
                    "rank": item.rank,
                    "member_key": item.canonical_key,
                    "count": int(item.primary_value),
                    "is_tied": item.is_tied,
                }
                for item in ranked_recalls.items
            ],
        },
        denominators={
            "valid_message_count": valid_cnt,
            "analyzable_text_message_count": analyzable_cnt,
        },
    )


@register_metric(
    metric_id="msg.latency",
    domain="msg",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    min_sample=5,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_msg_latency(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Reply latency (top-level ms subtraction) split by sender/receiver and cross_window."""
    edges = ctx.interactions()
    reply_edges = [
        e for e in edges if e.via_reply and e.latency_ms is not None and e.latency_ms >= 0
    ]
    cross_window_count = sum(1 for e in reply_edges if e.cross_window)

    within_cap: list[int] = []
    necro_count = 0
    sent_by_member: dict[str, list[int]] = defaultdict(list)
    recv_by_member: dict[str, list[int]] = defaultdict(list)
    member_first_edge_order: dict[str, int] = {}

    for idx, e in enumerate(reply_edges):
        assert e.latency_ms is not None
        if e.latency_ms > _LATENCY_CAP_MS:
            necro_count += 1
            continue
        within_cap.append(e.latency_ms)
        fm = str(e.from_member)
        tm = str(e.to_member)
        sent_by_member[fm].append(e.latency_ms)
        recv_by_member[tm].append(e.latency_ms)
        member_first_edge_order.setdefault(fm, idx)
        member_first_edge_order.setdefault(tm, idx)

    if len(within_cap) == 0:
        avail = (
            AvailabilityStatus.VALID_ZERO
            if len(reply_edges) == 0
            else AvailabilityStatus.INSUFFICIENT_SAMPLE
        )
        return MetricResult(
            metric_id="msg.latency",
            availability=avail,
            data={
                "scope": ctx.filters.interaction_scope.value,
                "sample_count": 0,
                "necro_reply_count": necro_count,
                "cross_window_count": cross_window_count,
                "median_ms": None,
                "p25_ms": None,
                "p75_ms": None,
                "p90_ms": None,
                "by_sender": [],
                "by_receiver": [],
            },
            denominators={"resolved_non_self_replies": len(reply_edges)},
            diagnostic_reason="已定位的非自引回复不足 5 条",
        )

    within_cap.sort()
    avail = (
        AvailabilityStatus.OK if len(within_cap) >= 5 else AvailabilityStatus.INSUFFICIENT_SAMPLE
    )

    def _member_stats(mapping: dict[str, list[int]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for mk, vals in mapping.items():
            if len(vals) < 3:
                continue
            sv = sorted(vals)
            rows.append(
                {
                    "member_key": mk,
                    "sample_count": len(sv),
                    "median_ms": _percentile(sv, 0.50),
                    "p25_ms": _percentile(sv, 0.25),
                    "p75_ms": _percentile(sv, 0.75),
                }
            )
        rows.sort(key=lambda r: (float(r["median_ms"]), str(r["member_key"])))
        return rows[:15]

    return MetricResult(
        metric_id="msg.latency",
        availability=avail,
        data={
            "scope": ctx.filters.interaction_scope.value,
            "cap_ms": _LATENCY_CAP_MS,
            "sample_count": len(within_cap),
            "necro_reply_count": necro_count,
            "cross_window_count": cross_window_count,
            "median_ms": _percentile(within_cap, 0.50),
            "p25_ms": _percentile(within_cap, 0.25),
            "p75_ms": _percentile(within_cap, 0.75),
            "p90_ms": _percentile(within_cap, 0.90),
            "by_sender": _member_stats(sent_by_member),
            "by_receiver": _member_stats(recv_by_member),
        },
        denominators={"within_cap_replies": len(within_cap), "total_replies": len(reply_edges)},
        diagnostic_reason=(
            None if avail == AvailabilityStatus.OK else "已定位回复样本少于 5 条，仅供参考"
        ),
    )


@register_metric(
    metric_id="rec.records",
    domain="rec",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    depends_on=("time.daily",),
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_rec_records(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Group records: longest message, busiest minute, same-second peak, image burst."""
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="rec.records",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    daily_data = ctx.dep("time.daily").data or {}

    # Longest analyzable text message (deterministic: char_count desc, ts_ms asc, msg_id asc)
    text_msgs = [m for m in valid if m.has_analyzable_text]
    longest_info: dict[str, Any] | None = None
    if text_msgs:
        best = min(text_msgs, key=lambda m: (-m.char_count, m.ts_ms, str(m.msg_id)))
        longest_info = {
            "msg_id": str(best.msg_id),
            "member_key": str(best.member_key),
            "char_count": best.char_count,
            "ts_ms": best.ts_ms,
            "preview": best.clean_text[:120],
        }

    # Same-second peak (messages & unique speakers in one second)
    sec_counts: Counter[int] = Counter()
    sec_speakers: dict[int, set[str]] = defaultdict(set)
    sec_first_ts: dict[int, int] = {}
    for m in valid:
        sec = m.ts_ms // 1000
        sec_counts[sec] += 1
        sec_speakers[sec].add(str(m.member_key))
        sec_first_ts.setdefault(sec, m.ts_ms)

    best_sec = min(sec_counts.keys(), key=lambda s: (-sec_counts[s], sec_first_ts[s], s))

    # Longest consecutive image burst
    best_burst_len = 0
    best_burst_start: int | None = None
    best_burst_end: int | None = None
    cur_len = 0
    cur_start: int | None = None
    for m in valid:
        has_img = any(e.elem_type == ElementType.IMAGE for e in m.elements)
        if has_img:
            if cur_len == 0:
                cur_start = m.ts_ms
            cur_len += 1
            if cur_len > best_burst_len:
                best_burst_len = cur_len
                best_burst_start = cur_start
                best_burst_end = m.ts_ms
        else:
            cur_len = 0
            cur_start = None

    return MetricResult(
        metric_id="rec.records",
        availability=AvailabilityStatus.OK,
        data={
            "longest_message": longest_info,
            "busiest_day": daily_data.get("busiest_day"),
            "busiest_minute": daily_data.get("busiest_minute"),
            "same_second_peak": {
                "ts_sec_ms": best_sec * 1000,
                "count": sec_counts[best_sec],
                "unique_speakers": len(sec_speakers[best_sec]),
            },
            "same_millisecond": {
                "availability": AvailabilityStatus.NOT_APPLICABLE.value,
                "reason": "毫秒时间戳由整秒换算，缺乏亚秒精度，暂缓同毫秒纪录",
            },
            "image_burst": {
                "max_consecutive_messages": best_burst_len,
                "start_ts_ms": best_burst_start,
                "end_ts_ms": best_burst_end,
            },
        },
        denominators={"valid_message_count": len(valid)},
    )
