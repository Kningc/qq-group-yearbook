"""M2.3 Meme / Topic / Sticker Propagation Timelines engine (ADR-003 §2.3).

Strictly distinguishes multi-person adoption from single-user spam, and NEVER calls the
first observed user the 'creator/originator'.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.domain.entities import CanonicalMessage
from app.domain.enums import ElementType
from app.measure.context import resolve_timezone
from app.measure.domains.meme_repeat import _PURE_PUNCT_RE, _norm_utterance

_ORIGIN_DISCLAIMER = (
    "首次观测成员仅代表当前数据集内最早记录到该词/梗/贴纸的发言人，绝不推断其为原创者。"
)
DORMANT_GAP_DAYS = 3


@dataclass(frozen=True)
class PropagationItem:
    item_kind: str  # "meme" | "topic" | "sticker"
    item_key: str
    label: str
    total_uses: int
    unique_adopters: int
    cross_day_recurrence_days: int
    first_observed_ts_ms: int
    first_observed_member_key: str
    first_observed_msg_id: str
    first_distinct_follower_ts_ms: int | None
    first_distinct_follower_member_key: str | None
    first_distinct_follower_msg_id: str | None
    peak_date: str
    peak_count: int
    dormant_gap_days_max: int
    revived: bool
    daily_points: list[dict[str, Any]]
    propagation_edges: list[dict[str, Any]]
    disclaimer: str = _ORIGIN_DISCLAIMER


def _build_propagation_item(
    *,
    item_kind: str,
    item_key: str,
    label: str,
    occurrences: list[
        tuple[int, int | None, int, str, str, date]
    ],  # (ts_ms, seq_num, canonical_idx, member_key, msg_id, local_date)
) -> PropagationItem | None:
    if len(occurrences) < 2:
        return None
    # Preserve canonical chronological tie-breaking: ts_ms -> numeric seq_num -> source order
    ordered = sorted(
        occurrences,
        key=lambda x: (x[0], 0 if x[1] is not None else 1, x[1] if x[1] is not None else 0, x[2]),
    )
    first_ts, _f_seq, _f_idx, first_mk, first_mid, _ = ordered[0]

    # Track chronological adoption order for distinct users
    adopters_first: list[tuple[int, str, str]] = [(first_ts, first_mk, first_mid)]
    seen_users: set[str] = {first_mk}
    for ts, _seq, _idx, mk, mid, _d in ordered[1:]:
        if mk not in seen_users:
            seen_users.add(mk)
            adopters_first.append((ts, mk, mid))

    # Strict separation: single-user spam (unique_adopters < 2) MUST NOT enter multi-user timelines
    if len(seen_users) < 2:
        return None

    follower_ts, follower_mk, follower_mid = adopters_first[1]

    # Build chronological adoption path subgraph (new adopter linked from latest prior user)
    prop_edges: list[dict[str, Any]] = []
    last_speaker_before: str = first_mk
    seen_so_far: set[str] = {first_mk}
    for ts, _seq, _idx, mk, mid, _d in ordered[1:]:
        if mk not in seen_so_far:
            prop_edges.append(
                {
                    "from_member": last_speaker_before,
                    "to_member": mk,
                    "ts_ms": ts,
                    "msg_id": mid,
                }
            )
            seen_so_far.add(mk)
        last_speaker_before = mk

    day_counts: Counter[date] = Counter()
    day_users: dict[date, set[str]] = defaultdict(set)
    for _ts, _seq, _idx, mk, _mid, d in ordered:
        day_counts[d] += 1
        day_users[d].add(mk)

    active_days_sorted = sorted(day_counts.keys())
    max_gap = 0
    for i in range(1, len(active_days_sorted)):
        gap = (active_days_sorted[i] - active_days_sorted[i - 1]).days - 1
        if gap > max_gap:
            max_gap = gap
    revived = max_gap >= DORMANT_GAP_DAYS

    peak_d = max(active_days_sorted, key=lambda d: (day_counts[d], -d.toordinal()))
    daily_points = [
        {
            "date": d.isoformat(),
            "count": day_counts[d],
            "unique_users": len(day_users[d]),
        }
        for d in active_days_sorted
    ]

    return PropagationItem(
        item_kind=item_kind,
        item_key=item_key,
        label=label,
        total_uses=len(ordered),
        unique_adopters=len(seen_users),
        cross_day_recurrence_days=len(active_days_sorted),
        first_observed_ts_ms=first_ts,
        first_observed_member_key=first_mk,
        first_observed_msg_id=first_mid,
        first_distinct_follower_ts_ms=follower_ts,
        first_distinct_follower_member_key=follower_mk,
        first_distinct_follower_msg_id=follower_mid,
        peak_date=peak_d.isoformat(),
        peak_count=day_counts[peak_d],
        dormant_gap_days_max=max_gap,
        revived=revived,
        daily_points=daily_points,
        propagation_edges=prop_edges,
    )


def compute_propagation_timelines(
    valid_messages: Sequence[CanonicalMessage],
    tokens_per_msg: Sequence[Sequence[str]],
    *,
    kind: str = "all",
    timezone: str = "Asia/Shanghai",
    top_n: int = 15,
) -> dict[str, Any]:
    """Compute propagation timelines for memes, topics, and stickers (no single-user spam)."""
    tz = resolve_timezone(timezone)
    meme_occ: dict[str, list[tuple[int, int | None, int, str, str, date]]] = defaultdict(list)
    topic_occ: dict[str, list[tuple[int, int | None, int, str, str, date]]] = defaultdict(list)
    sticker_occ: dict[str, list[tuple[int, int | None, int, str, str, date]]] = defaultdict(list)

    for order_idx, (msg, toks) in enumerate(zip(valid_messages, tokens_per_msg, strict=True)):
        mk = str(msg.member_key)
        mid = str(msg.msg_id)
        d = datetime.fromtimestamp(msg.ts_ms / 1000.0, tz=tz).date()
        entry = (msg.ts_ms, msg.seq_num, order_idx, mk, mid, d)

        if kind in ("all", "meme") and msg.has_analyzable_text:
            norm = _norm_utterance(msg.clean_text)
            if norm and 1 <= len(norm) <= 16 and not _PURE_PUNCT_RE.match(norm):
                meme_occ[norm].append(entry)

        if kind in ("all", "topic") and toks:
            for t in set(toks):
                topic_occ[t].append(entry)

        if kind in ("all", "sticker"):
            for e in msg.elements:
                if e.elem_type == ElementType.IMAGE and e.sub_type == "sticker" and e.md5:
                    sticker_occ[e.md5.lower()].append(entry)

    def _collect(
        occ_map: dict[str, list[tuple[int, int | None, int, str, str, date]]],
        item_kind: str,
        min_uses: int,
    ) -> tuple[list[dict[str, Any]], int]:
        items: list[PropagationItem] = []
        spam_excluded = 0
        for key, rows in occ_map.items():
            if len(rows) < min_uses:
                continue
            users = {r[3] for r in rows}
            if len(users) < 2:
                spam_excluded += 1
                continue
            built = _build_propagation_item(
                item_kind=item_kind,
                item_key=key,
                label=key if item_kind != "sticker" else f"贴纸 {key[:8]}",
                occurrences=rows,
            )
            if built is not None:
                items.append(built)

        items.sort(
            key=lambda x: (
                -x.unique_adopters,
                -x.total_uses,
                x.first_observed_ts_ms,
                x.item_key,
            )
        )
        return (
            [
                {
                    "item_kind": it.item_kind,
                    "item_key": it.item_key,
                    "label": it.label,
                    "total_uses": it.total_uses,
                    "unique_adopters": it.unique_adopters,
                    "cross_day_recurrence_days": it.cross_day_recurrence_days,
                    "first_observed_ts_ms": it.first_observed_ts_ms,
                    "first_observed_member_key": it.first_observed_member_key,
                    "first_observed_msg_id": it.first_observed_msg_id,
                    "first_distinct_follower_ts_ms": it.first_distinct_follower_ts_ms,
                    "first_distinct_follower_member_key": it.first_distinct_follower_member_key,
                    "first_distinct_follower_msg_id": it.first_distinct_follower_msg_id,
                    "peak_date": it.peak_date,
                    "peak_count": it.peak_count,
                    "dormant_gap_days_max": it.dormant_gap_days_max,
                    "revived": it.revived,
                    "daily_points": it.daily_points,
                    "propagation_edges": it.propagation_edges,
                    "disclaimer": it.disclaimer,
                }
                for it in items[:top_n]
            ],
            spam_excluded,
        )

    memes_list, meme_spam = _collect(meme_occ, "meme", min_uses=3)
    topics_list, topic_spam = _collect(topic_occ, "topic", min_uses=4)
    stickers_list, sticker_spam = _collect(sticker_occ, "sticker", min_uses=2)

    return {
        "disclaimer": _ORIGIN_DISCLAIMER,
        "memes": memes_list,
        "topics": topics_list,
        "stickers": stickers_list,
        "single_user_spam_excluded": {
            "meme": meme_spam,
            "topic": topic_spam,
            "sticker": sticker_spam,
        },
    }
