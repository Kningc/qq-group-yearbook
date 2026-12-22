"""Group memory archaeology engine (first appearance, historical peaks, adoption curve).

Pure composite layer: takes matched CanonicalMessages (from three-tier search) and computes
deterministic timeline peaks, first observed occurrence, first distinct follower, and
a ready-to-pin highlight summary. Never calls first observer 'creator/originator'.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from app.measure.context import resolve_timezone


class _MemoryHitLike(Protocol):
    """Minimal message metadata required by memory archaeology (CanonicalMessage or lightweight)."""

    @property
    def msg_id(self) -> object: ...

    @property
    def ts_ms(self) -> int: ...

    @property
    def seq_num(self) -> int | None: ...

    @property
    def member_key(self) -> object: ...


@dataclass(frozen=True)
class MemoryPeakNode:
    """Single historical peak bucket (daily) for a searched term/meme."""

    date: str
    count: int
    unique_speakers: int
    start_ts_ms: int
    end_ts_ms: int
    anchor_msg_id: str


@dataclass(frozen=True)
class MemoryArchaeologyResult:
    """Structured memory archaeology summary for a query inside a Dataset."""

    query: str
    total_hits: int
    unique_speakers: int
    active_days: int
    first_observed_msg_id: str | None
    first_observed_ts_ms: int | None
    first_observed_member_key: str | None
    first_distinct_follower_msg_id: str | None
    first_distinct_follower_ts_ms: int | None
    first_distinct_follower_member_key: str | None
    last_observed_msg_id: str | None
    last_observed_ts_ms: int | None
    daily_curve: list[dict[str, object]]
    peaks: list[MemoryPeakNode]
    top_users: list[dict[str, object]]
    disclaimer: str


def build_memory_archaeology(
    query: str,
    matched_messages: Sequence[_MemoryHitLike],
    *,
    timezone: str = "Asia/Shanghai",
    peak_limit: int = 8,
) -> MemoryArchaeologyResult:
    """Analyze chronologically ordered hits to produce first appearance & historical peak nodes."""
    disclaimer = (
        "首次观测时间仅代表当前数据集内的最早出现记录，不推断该词或梗的真实原创者或群外起源。"
    )
    if not matched_messages:
        return MemoryArchaeologyResult(
            query=query,
            total_hits=0,
            unique_speakers=0,
            active_days=0,
            first_observed_msg_id=None,
            first_observed_ts_ms=None,
            first_observed_member_key=None,
            first_distinct_follower_msg_id=None,
            first_distinct_follower_ts_ms=None,
            first_distinct_follower_member_key=None,
            last_observed_msg_id=None,
            last_observed_ts_ms=None,
            daily_curve=[],
            peaks=[],
            top_users=[],
            disclaimer=disclaimer,
        )

    tz: ZoneInfo = resolve_timezone(timezone)
    ordered = [
        m
        for _idx, m in sorted(
            enumerate(matched_messages),
            key=lambda pair: (
                pair[1].ts_ms,
                0 if pair[1].seq_num is not None else 1,
                pair[1].seq_num if pair[1].seq_num is not None else 0,
                int(getattr(pair[1], "source_order", pair[0])),
                pair[0],
            ),
        )
    ]

    first = ordered[0]
    last = ordered[-1]
    first_mk = str(first.member_key)

    first_follower: _MemoryHitLike | None = None
    for m in ordered[1:]:
        if str(m.member_key) != first_mk:
            first_follower = m
            break

    day_counts: Counter[str] = Counter()
    day_speakers: dict[str, set[str]] = defaultdict(set)
    day_bounds: dict[str, list[int]] = {}
    day_anchor: dict[str, str] = {}
    user_counts: Counter[str] = Counter()
    user_first_ts: dict[str, int] = {}

    for m in ordered:
        mk = str(m.member_key)
        d_str = datetime.fromtimestamp(m.ts_ms / 1000.0, tz=tz).date().isoformat()
        day_counts[d_str] += 1
        day_speakers[d_str].add(mk)
        if d_str not in day_bounds:
            day_bounds[d_str] = [m.ts_ms, m.ts_ms]
            day_anchor[d_str] = str(m.msg_id)
        else:
            day_bounds[d_str][1] = m.ts_ms
        user_counts[mk] += 1
        if mk not in user_first_ts:
            user_first_ts[mk] = m.ts_ms

    daily_curve: list[dict[str, object]] = [
        {
            "date": d,
            "count": day_counts[d],
            "unique_speakers": len(day_speakers[d]),
            "anchor_msg_id": day_anchor[d],
        }
        for d in sorted(day_counts.keys())
    ]

    peak_days = sorted(
        day_counts.keys(),
        key=lambda d: (-day_counts[d], -len(day_speakers[d]), day_bounds[d][0], d),
    )[:peak_limit]
    peaks = [
        MemoryPeakNode(
            date=d,
            count=day_counts[d],
            unique_speakers=len(day_speakers[d]),
            start_ts_ms=day_bounds[d][0],
            end_ts_ms=day_bounds[d][1],
            anchor_msg_id=day_anchor[d],
        )
        for d in peak_days
    ]

    top_users: list[dict[str, object]] = [
        {"member_key": mk, "count": cnt, "first_ts_ms": user_first_ts[mk]}
        for mk, cnt in sorted(
            user_counts.items(),
            key=lambda kv: (-kv[1], user_first_ts[kv[0]], kv[0]),
        )[:10]
    ]

    return MemoryArchaeologyResult(
        query=query,
        total_hits=len(ordered),
        unique_speakers=len(user_counts),
        active_days=len(day_counts),
        first_observed_msg_id=str(first.msg_id),
        first_observed_ts_ms=first.ts_ms,
        first_observed_member_key=first_mk,
        first_distinct_follower_msg_id=str(first_follower.msg_id) if first_follower else None,
        first_distinct_follower_ts_ms=first_follower.ts_ms if first_follower else None,
        first_distinct_follower_member_key=(
            str(first_follower.member_key) if first_follower else None
        ),
        last_observed_msg_id=str(last.msg_id),
        last_observed_ts_ms=last.ts_ms,
        daily_curve=daily_curve,
        peaks=peaks,
        top_users=top_users,
        disclaimer=disclaimer,
    )
