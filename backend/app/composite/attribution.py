"""Exact additive change attribution between two periods of one dataset (ADR-004 §5).

All arithmetic uses integers and `Fraction`; floats appear only in the returned values, and
`residual` reports the remaining float rounding error (guaranteed < 1e-9).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from app.composite.period_profile import ScopeProfile
from app.domain.enums import AvailabilityStatus
from app.measure.ranking import RankCandidate, rank_candidates

COMPARE_ALGORITHM_VERSION = "4.0.0"
ATTRIBUTION_DISCLAIMER = "统计贡献分解（记录事实），不作因果断言。"
MIN_VALID_PER_PERIOD = 20
MIN_ANALYZABLE_PER_PERIOD = 20
MIN_ANALYZABLE_TOTAL = 50
MIN_TERM_HITS = 3
MIN_PAIR_WEIGHT = 3
MIN_EDGES = 3
TOP_TERM_RANK = 20
TOP_CORE_RANK = 10
TOP_MEMBERS_PER_GROUP = 8

GROUP_CONTINUING, GROUP_LOST, GROUP_NEW = "continuing", "lost", "new"


@dataclass(frozen=True)
class MemberContribution:
    member_key: str
    value_a: int
    value_b: int
    contribution: float
    share_of_delta: float | None
    share_of_group: float


@dataclass(frozen=True)
class GroupContribution:
    group: str
    member_count: int
    value_a: int
    value_b: int
    contribution: float
    share_of_delta: float | None
    top_members: tuple[MemberContribution, ...]
    others_count: int
    others_contribution: float


@dataclass(frozen=True)
class Decomposition:
    """`delta == Σ groups.contribution` and each group equals its members plus `others`."""

    value_a: float
    value_b: float
    delta: float
    residual: float
    reference: str  # "continuing_mean" | "none" | "not_needed"
    groups: tuple[GroupContribution, ...]


@dataclass(frozen=True)
class BucketDelta:
    bucket: int
    count_a: int
    count_b: int
    delta: int
    share_a: float | None
    share_b: float | None
    per_day_a: float | None
    per_day_b: float | None
    delta_per_day: float | None


@dataclass(frozen=True)
class BucketAttribution:
    buckets: tuple[BucketDelta, ...]
    rank_basis: str  # "delta" | "delta_per_day"
    top_increase: tuple[int, ...]
    top_decrease: tuple[int, ...]
    distribution_shift: float | None  # total variation distance between both share vectors


@dataclass(frozen=True)
class TermDelta:
    term: str
    count_a: int
    count_b: int
    rate_a: float
    rate_b: float
    delta_rate: float
    pct_change: float | None
    rank_a: int | None
    rank_b: int | None
    users_a: int
    users_b: int


@dataclass(frozen=True)
class TopicAttribution:
    availability: AvailabilityStatus
    diagnostic_reason: str | None
    analyzable_a: int
    analyzable_b: int
    rising: tuple[TermDelta, ...] = ()
    cooling: tuple[TermDelta, ...] = ()
    entered: tuple[TermDelta, ...] = ()
    exited: tuple[TermDelta, ...] = ()


@dataclass(frozen=True)
class PairDelta:
    member_a: str
    member_b: str
    count_a: int
    count_b: int
    delta: int
    status: str  # "new" | "strengthened" | "weakened" | "vanished"
    share_of_delta: float | None


@dataclass(frozen=True)
class CoreRankChange:
    member_key: str
    rank_a: int | None
    rank_b: int | None
    pagerank_a: float | None
    pagerank_b: float | None
    rank_change: int | None  # positive = moved up


@dataclass(frozen=True)
class NetworkAttribution:
    availability: AvailabilityStatus
    diagnostic_reason: str | None
    interactions_a: int
    interactions_b: int
    increased_pairs: tuple[PairDelta, ...] = ()
    decreased_pairs: tuple[PairDelta, ...] = ()
    core_changes: tuple[CoreRankChange, ...] = ()


def _share(part: Fraction, delta: Fraction) -> float | None:
    return float(part / delta) if delta else None


def _build_decomposition(
    counts_a: Mapping[str, int],
    counts_b: Mapping[str, int],
    contributions: Mapping[str, Mapping[str, Fraction]],
    first_ts: Mapping[str, int],
    *,
    value_a: Fraction,
    value_b: Fraction,
    reference: str,
    top_n: int,
) -> Decomposition:
    delta = value_b - value_a
    groups: list[GroupContribution] = []
    for name in (GROUP_CONTINUING, GROUP_LOST, GROUP_NEW):
        per_member = contributions[name]
        total = sum(per_member.values(), Fraction(0))
        magnitude = sum((abs(v) for v in per_member.values()), Fraction(0))
        ordered = sorted(per_member, key=lambda k: (-abs(per_member[k]), first_ts.get(k, 0), k))
        shown = [k for k in ordered[:top_n] if per_member[k] != 0]
        rest = [k for k in ordered if k not in set(shown)]
        groups.append(
            GroupContribution(
                group=name,
                member_count=len(per_member),
                value_a=sum(counts_a.get(k, 0) for k in per_member),
                value_b=sum(counts_b.get(k, 0) for k in per_member),
                contribution=float(total),
                share_of_delta=_share(total, delta),
                top_members=tuple(
                    MemberContribution(
                        member_key=k,
                        value_a=counts_a.get(k, 0),
                        value_b=counts_b.get(k, 0),
                        contribution=float(per_member[k]),
                        share_of_delta=_share(per_member[k], delta),
                        share_of_group=float(abs(per_member[k]) / magnitude) if magnitude else 0.0,
                    )
                    for k in shown
                ),
                others_count=len(rest),
                others_contribution=float(sum((per_member[k] for k in rest), Fraction(0))),
            )
        )
    delta_f = float(delta)
    return Decomposition(
        value_a=float(value_a),
        value_b=float(value_b),
        delta=delta_f,
        residual=math.fsum([*(g.contribution for g in groups), -delta_f]),
        reference=reference,
        groups=tuple(groups),
    )


def decompose_member_change(
    counts_a: Mapping[str, int],
    counts_b: Mapping[str, int],
    *,
    first_ts: Mapping[str, int] | None = None,
    top_n: int = TOP_MEMBERS_PER_GROUP,
) -> tuple[Decomposition, Decomposition]:
    """Return exact `(total, per_capita)` decompositions over continuing/lost/new members."""
    a = {k: v for k, v in counts_a.items() if v > 0}
    b = {k: v for k, v in counts_b.items() if v > 0}
    if not a or not b:
        raise ValueError("Per-capita change is undefined when a period has no active member")
    ts = first_ts or {}
    stay, lost, new = sorted(a.keys() & b.keys()), sorted(a.keys() - b.keys()), sorted(b.keys() - a)
    n_a, n_b, n_0 = len(a), len(b), len(stay)
    v_a, v_b = sum(a.values()), sum(b.values())

    total = _build_decomposition(
        a,
        b,
        {
            GROUP_CONTINUING: {k: Fraction(b[k] - a[k]) for k in stay},
            GROUP_LOST: {k: Fraction(-a[k]) for k in lost},
            GROUP_NEW: {k: Fraction(b[k]) for k in new},
        },
        ts,
        value_a=Fraction(v_a),
        value_b=Fraction(v_b),
        reference="not_needed",
        top_n=top_n,
    )
    ref_a = Fraction(sum(a[k] for k in stay), n_0) if n_0 else Fraction(0)
    ref_b = Fraction(sum(b[k] for k in stay), n_0) if n_0 else Fraction(0)
    per_capita = _build_decomposition(
        a,
        b,
        {
            GROUP_CONTINUING: {k: Fraction(b[k] - a[k], n_0) for k in stay},
            GROUP_LOST: {k: -(a[k] - ref_a) / n_a for k in lost},
            GROUP_NEW: {k: (b[k] - ref_b) / n_b for k in new},
        },
        ts,
        value_a=Fraction(v_a, n_a),
        value_b=Fraction(v_b, n_b),
        reference="continuing_mean" if n_0 else "none",
        top_n=top_n,
    )
    return total, per_capita


def attribute_buckets(
    counts_a: Sequence[int],
    counts_b: Sequence[int],
    days_a: Sequence[int],
    days_b: Sequence[int],
    *,
    equal_length: bool,
    top_n: int = 3,
) -> BucketAttribution:
    """Hour-of-day / weekday deltas; `days_*[i]` = calendar days on which bucket i occurs."""
    total_a, total_b = sum(counts_a), sum(counts_b)
    buckets: list[BucketDelta] = []
    for i, (ca, cb) in enumerate(zip(counts_a, counts_b, strict=True)):
        pa = ca / days_a[i] if days_a[i] else None
        pb = cb / days_b[i] if days_b[i] else None
        buckets.append(
            BucketDelta(
                bucket=i,
                count_a=ca,
                count_b=cb,
                delta=cb - ca,
                share_a=ca / total_a if total_a else None,
                share_b=cb / total_b if total_b else None,
                per_day_a=pa,
                per_day_b=pb,
                delta_per_day=pb - pa if pa is not None and pb is not None else None,
            )
        )

    def value(d: BucketDelta) -> float:
        return float(d.delta) if equal_length else (d.delta_per_day or 0.0)

    shift = None
    if total_a and total_b:
        shift = 0.5 * math.fsum(abs((d.share_b or 0.0) - (d.share_a or 0.0)) for d in buckets)
    return BucketAttribution(
        buckets=tuple(buckets),
        rank_basis="delta" if equal_length else "delta_per_day",
        top_increase=tuple(
            d.bucket
            for d in sorted(buckets, key=lambda d: (-value(d), d.bucket))[:top_n]
            if value(d) > 0
        ),
        top_decrease=tuple(
            d.bucket
            for d in sorted(buckets, key=lambda d: (value(d), d.bucket))[:top_n]
            if value(d) < 0
        ),
        distribution_shift=shift,
    )


def _term_ranks(p: ScopeProfile) -> dict[str, int]:
    """Positions inside this period's Top-K board (ordinal, deterministic tie-break)."""
    board = rank_candidates(
        [
            RankCandidate(term, float(cnt), p.term_first_ts[term], None)
            for term, cnt in p.term_counts.items()
            if cnt >= MIN_TERM_HITS
        ],
        top_n=TOP_TERM_RANK,
    )
    return {item.canonical_key: pos for pos, item in enumerate(board.items, start=1)}


def attribute_topics(a: ScopeProfile, b: ScopeProfile, *, top_n: int = 12) -> TopicAttribution:
    """Rising/cooling terms by mentions per 1000 analyzable texts plus board entries & exits."""
    na, nb = a.analyzable_count, b.analyzable_count
    if min(na, nb) < MIN_ANALYZABLE_PER_PERIOD or na + nb < MIN_ANALYZABLE_TOTAL:
        return TopicAttribution(
            AvailabilityStatus.INSUFFICIENT_SAMPLE,
            f"热词对比要求两期可分析文本各不少于 {MIN_ANALYZABLE_PER_PERIOD} 条、"
            f"合计不少于 {MIN_ANALYZABLE_TOTAL} 条（当前 {na} / {nb}）",
            na,
            nb,
        )
    ranks_a, ranks_b = _term_ranks(a), _term_ranks(b)
    items: dict[str, TermDelta] = {}
    for term in a.term_counts.keys() | b.term_counts.keys():
        ca, cb = a.term_counts[term], b.term_counts[term]
        if max(ca, cb) < MIN_TERM_HITS:
            continue
        ra, rb = ca * 1000 / na, cb * 1000 / nb
        items[term] = TermDelta(
            term=term,
            count_a=ca,
            count_b=cb,
            rate_a=ra,
            rate_b=rb,
            delta_rate=rb - ra,
            pct_change=(rb - ra) / ra if ca else None,
            rank_a=ranks_a.get(term),
            rank_b=ranks_b.get(term),
            users_a=len(a.term_users.get(term, ())),
            users_b=len(b.term_users.get(term, ())),
        )

    def first_seen(t: TermDelta) -> int:
        stamps = [p.term_first_ts[t.term] for p in (a, b) if t.term in p.term_first_ts]
        return min(stamps)

    both = [t for t in items.values() if t.count_a and t.count_b]
    rising = sorted(
        (t for t in both if t.delta_rate > 0), key=lambda t: (-t.delta_rate, first_seen(t), t.term)
    )
    cooling = sorted(
        (t for t in both if t.delta_rate < 0), key=lambda t: (t.delta_rate, first_seen(t), t.term)
    )
    return TopicAttribution(
        AvailabilityStatus.OK,
        None,
        na,
        nb,
        rising=tuple(rising[:top_n]),
        cooling=tuple(cooling[:top_n]),
        entered=tuple(items[t] for t in ranks_b if t not in ranks_a),
        exited=tuple(items[t] for t in ranks_a if t not in ranks_b),
    )


def _pair_status(ca: int, cb: int) -> str:
    if ca == 0:
        return "new"
    if cb == 0:
        return "vanished"
    return "strengthened" if cb > ca else "weakened"


def attribute_network(a: ScopeProfile, b: ScopeProfile, *, top_n: int = 10) -> NetworkAttribution:
    """Explicit-interaction pair deltas and core-member PageRank rank movement."""
    ia, ib = a.interaction_total, b.interaction_total
    if ia == 0 and ib == 0:
        return NetworkAttribution(
            AvailabilityStatus.VALID_ZERO, "两期在当前互动范围内均无明确互动", ia, ib
        )
    if min(ia, ib) < MIN_EDGES:
        return NetworkAttribution(
            AvailabilityStatus.INSUFFICIENT_SAMPLE,
            f"网络对比要求两期明确互动各不少于 {MIN_EDGES} 次（当前 {ia} / {ib}）",
            ia,
            ib,
        )
    delta_total = ib - ia
    pairs: list[tuple[int, PairDelta]] = []
    for key in a.pair_weights.keys() | b.pair_weights.keys():
        ca, cb = a.pair_weights[key], b.pair_weights[key]
        if max(ca, cb) < MIN_PAIR_WEIGHT or ca == cb:
            continue
        stamps = [p.pair_first_ts[key] for p in (a, b) if key in p.pair_first_ts]
        pairs.append(
            (
                min(stamps, default=0),
                PairDelta(
                    member_a=key[0],
                    member_b=key[1],
                    count_a=ca,
                    count_b=cb,
                    delta=cb - ca,
                    status=_pair_status(ca, cb),
                    share_of_delta=(cb - ca) / delta_total if delta_total else None,
                ),
            )
        )
    pairs.sort(key=lambda it: (-abs(it[1].delta), it[0], it[1].member_a, it[1].member_b))
    return NetworkAttribution(
        AvailabilityStatus.OK,
        None,
        ia,
        ib,
        increased_pairs=tuple([p for _, p in pairs if p.delta > 0][:top_n]),
        decreased_pairs=tuple([p for _, p in pairs if p.delta < 0][:top_n]),
        core_changes=_core_changes(a, b),
    )


def _core_changes(a: ScopeProfile, b: ScopeProfile) -> tuple[CoreRankChange, ...]:
    ranks_a = {str(n["member_key"]): i for i, n in enumerate(a.network_nodes, start=1)}
    ranks_b = {str(n["member_key"]): i for i, n in enumerate(b.network_nodes, start=1)}
    pr_a = {str(n["member_key"]): float(n["pagerank"]) for n in a.network_nodes}
    pr_b = {str(n["member_key"]): float(n["pagerank"]) for n in b.network_nodes}
    keys = {k for r in (ranks_a, ranks_b) for k, pos in r.items() if pos <= TOP_CORE_RANK}
    missing = len(ranks_a) + len(ranks_b) + 1
    result = []
    for k in sorted(keys, key=lambda k: (ranks_b.get(k, missing), ranks_a.get(k, missing), k)):
        ra, rb = ranks_a.get(k), ranks_b.get(k)
        result.append(
            CoreRankChange(
                member_key=k,
                rank_a=ra,
                rank_b=rb,
                pagerank_a=pr_a.get(k),
                pagerank_b=pr_b.get(k),
                rank_change=ra - rb if ra is not None and rb is not None else None,
            )
        )
    return tuple(result)
