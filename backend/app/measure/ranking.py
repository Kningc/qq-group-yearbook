"""Unified deterministic Top-N leaderboard ranking with standard competition ties.

Ordering invariant (docs/指标口径.md §5):
1. Primary value descending
2. `first_ts_ms` ascending
3. `canonical_key` ascending (lexicographical)
Local file availability NEVER participates in sorting.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Generic, TypeVar

from app.domain.metrics import RankingItem, TieBreakKey

T = TypeVar("T")

TIE_BREAK_RULE = "primary_desc,first_ts_ms_asc,canonical_key_asc"


@dataclass(frozen=True)
class RankCandidate(Generic[T]):
    """Input entry before deterministic sorting and competition rank assignment."""

    canonical_key: str
    primary_value: float
    first_ts_ms: int
    payload: T


@dataclass(frozen=True)
class RankedLeaderboard(Generic[T]):
    """Deterministic Top-N leaderboard with tie metadata."""

    items: list[RankingItem[T]]
    total_candidates: int
    has_cutoff_tie: bool
    tie_break_rule: str = TIE_BREAK_RULE


def rank_candidates(
    candidates: Iterable[RankCandidate[T]],
    *,
    top_n: int | None = None,
) -> RankedLeaderboard[T]:
    """Sort candidates deterministically, assign competition ranks (1, 2, 2, 4), and slice Top-N."""
    materialized = list(candidates)
    if not materialized:
        return RankedLeaderboard(items=[], total_candidates=0, has_cutoff_tie=False)

    ordered = sorted(
        materialized,
        key=lambda c: TieBreakKey(
            primary_value=c.primary_value,
            first_ts_ms=c.first_ts_ms,
            canonical_key=c.canonical_key,
        ).sort_tuple(),
    )

    value_counts = Counter(c.primary_value for c in ordered)
    ranked: list[RankingItem[T]] = []
    current_rank = 0
    prev_val: float | None = None

    for idx, cand in enumerate(ordered, start=1):
        if prev_val is None or cand.primary_value != prev_val:
            current_rank = idx
            prev_val = cand.primary_value
        ranked.append(
            RankingItem(
                rank=current_rank,
                canonical_key=cand.canonical_key,
                primary_value=cand.primary_value,
                first_ts_ms=cand.first_ts_ms,
                payload=cand.payload,
                is_tied=value_counts[cand.primary_value] > 1,
            )
        )

    has_cutoff_tie = False
    sliced = ranked
    if top_n is not None and top_n >= 0 and len(ranked) > top_n:
        if top_n > 0 and ranked[top_n - 1].primary_value == ranked[top_n].primary_value:
            has_cutoff_tie = True
        sliced = ranked[:top_n]

    return RankedLeaderboard(
        items=sliced,
        total_candidates=len(ranked),
        has_cutoff_tie=has_cutoff_tie,
    )
