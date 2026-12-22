"""Composite engines: monthly/window relationship evolution & two-member pair comparison."""

from __future__ import annotations

import calendar
import statistics
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from app.domain.entities import CanonicalMessage, InteractionEdge
from app.domain.enums import AvailabilityStatus
from app.measure.context import resolve_timezone
from app.measure.domains.network_graph import compute_full_graph_metrics

# A month the records only partly cover is shown from this many days on, marked as partial.
MIN_PARTIAL_MONTH_DAYS = 7
_MAX_LATENCY_MS = 86_400_000  # 24 hours (ADR / spec unified cap)


@dataclass(frozen=True)
class EvolutionResult:
    """Monthly or equal-length sliding-window relationship evolution output."""

    availability: AvailabilityStatus
    granularity: str
    scope: str
    periods: list[dict[str, Any]]
    core_trajectories: list[dict[str, Any]]
    pair_trajectories: list[dict[str, Any]]
    diagnostic_reason: str | None = None
    touched_months: list[str] = field(default_factory=list)
    complete_months: list[str] = field(default_factory=list)
    window_days: int | None = None
    excluded_partial_days: int = 0


def _find_complete_calendar_months(
    first_date: date,
    last_date: date,
    months_present: list[str],
) -> list[str]:
    """Return touched months fully covered (`day 1 .. last day`) by `[first_date, last_date]`."""
    complete: list[str] = []
    for ym in months_present:
        y_str, m_str = ym.split("-")
        y, m = int(y_str), int(m_str)
        m_start = date(y, m, 1)
        m_end = date(y, m, calendar.monthrange(y, m)[1])
        if first_date <= m_start and last_date >= m_end:
            complete.append(ym)
    return complete


def _month_coverage(ym: str, first_date: date, last_date: date) -> tuple[int, int]:
    """Return `(days inside the records, days in the month)`."""
    y, m = (int(part) for part in ym.split("-"))
    size = calendar.monthrange(y, m)[1]
    start, end = max(first_date, date(y, m, 1)), min(last_date, date(y, m, size))
    return max(0, (end - start).days + 1), size


def _bucket_period_key(
    ts_ms: int,
    *,
    use_months: bool,
    first_date: date,
    num_windows: int,
    window_days: int,
    tz: Any,
) -> str | None:
    """Return comparable complete period key, or None if timestamp falls in a partial tail."""
    dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=tz)
    if use_months:
        return f"{dt.year:04d}-{dt.month:02d}"
    day_idx = (dt.date() - first_date).days
    if day_idx < 0 or day_idx >= num_windows * window_days:
        return None
    win_idx = day_idx // window_days
    start_d = first_date + timedelta(days=win_idx * window_days)
    return f"W{win_idx + 1} ({start_d.isoformat()})"


def compute_relationship_evolution(
    valid_messages: Sequence[CanonicalMessage],
    edges: Sequence[InteractionEdge],
    *,
    scope: str,
    confirmed_bots: set[str],
    timezone: str = "Asia/Shanghai",
) -> EvolutionResult:
    """Compute per-period core members, communities, and top pair migration trajectories."""
    if not valid_messages:
        return EvolutionResult(
            availability=AvailabilityStatus.NOT_APPLICABLE,
            granularity="monthly",
            scope=scope,
            periods=[],
            core_trajectories=[],
            pair_trajectories=[],
            diagnostic_reason="无有效发言记录",
        )

    tz = resolve_timezone(timezone)
    msg_ts: dict[str, int] = {str(m.msg_id): m.ts_ms for m in valid_messages}
    months_present = sorted(
        {datetime.fromtimestamp(m.ts_ms / 1000.0, tz=tz).strftime("%Y-%m") for m in valid_messages}
    )

    first_date = datetime.fromtimestamp(valid_messages[0].ts_ms / 1000.0, tz=tz).date()
    last_date = datetime.fromtimestamp(valid_messages[-1].ts_ms / 1000.0, tz=tz).date()
    span_calendar_days = (last_date - first_date).days + 1
    complete_months = _find_complete_calendar_months(first_date, last_date, months_present)

    if span_calendar_days < 14:
        return EvolutionResult(
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            granularity="sliding_window",
            scope=scope,
            periods=[],
            core_trajectories=[],
            pair_trajectories=[],
            diagnostic_reason="记录跨度不足 14 个自然日，无法计算关系演化轨迹",
            touched_months=months_present,
            complete_months=complete_months,
        )

    use_months = len(complete_months) >= 2
    shown_months = {
        ym
        for ym in months_present
        if _month_coverage(ym, first_date, last_date)[0] >= MIN_PARTIAL_MONTH_DAYS
    }
    granularity = "monthly" if use_months else "sliding_window"
    num_windows = min(6, max(2, span_calendar_days // 7))
    # Floor division ensures every sliding window has EXACTLY `window_days` calendar days;
    # any trailing remainder (< num_windows days) is excluded from comparable periods.
    window_days = max(7, span_calendar_days // num_windows)

    def _collect_buckets(
        as_months: bool,
        *,
        win_origin: date = first_date,
    ) -> tuple[dict[str, set[str]], dict[str, list[InteractionEdge]]]:
        spks: dict[str, set[str]] = defaultdict(set)
        pedges: dict[str, list[InteractionEdge]] = defaultdict(list)
        for m in valid_messages:
            mk = str(m.member_key)
            if scope == "human_only" and mk in confirmed_bots:
                continue
            if scope == "bot_bot" and mk not in confirmed_bots:
                continue
            pk = _bucket_period_key(
                m.ts_ms,
                use_months=as_months,
                first_date=win_origin,
                num_windows=num_windows,
                window_days=window_days,
                tz=tz,
            )
            if pk is None or (as_months and pk not in shown_months):
                continue
            spks[pk].add(mk)
        for e in edges:
            ts = msg_ts.get(str(e.msg_id))
            if ts is None:
                continue
            pk = _bucket_period_key(
                ts,
                use_months=as_months,
                first_date=win_origin,
                num_windows=num_windows,
                window_days=window_days,
                tz=tz,
            )
            if pk is None or (as_months and pk not in shown_months):
                continue
            pedges[pk].append(e)
        return spks, pedges

    period_speakers, period_edges = _collect_buckets(use_months)
    if use_months and len(period_speakers) < 2:
        use_months = False
        granularity = "sliding_window"
        period_speakers, period_edges = _collect_buckets(False)

    excluded_partial_days = (
        0 if use_months else max(0, span_calendar_days - num_windows * window_days)
    )
    ordered_periods = sorted(period_speakers.keys())
    if len(ordered_periods) < 2:
        return EvolutionResult(
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            granularity=granularity,
            scope=scope,
            periods=[],
            core_trajectories=[],
            pair_trajectories=[],
            diagnostic_reason="有效活跃周期少于 2 期，无法生成关系演化",
            touched_months=months_present,
            complete_months=complete_months,
            window_days=None if use_months else window_days,
            excluded_partial_days=excluded_partial_days,
        )

    period_snapshots: list[dict[str, Any]] = []
    member_total_pr: Counter[str] = Counter()
    member_period_ranks: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pair_total_weight: Counter[tuple[str, str]] = Counter()
    pair_period_weights: dict[tuple[str, str], dict[str, int]] = defaultdict(dict)

    period_days: dict[str, int] = {}

    for pk in ordered_periods:
        covered, size = (
            _month_coverage(pk, first_date, last_date) if use_months else (window_days, window_days)
        )
        period_days[pk] = covered
        spks = sorted(period_speakers[pk])
        p_edges = period_edges.get(pk, [])
        gm = compute_full_graph_metrics(spks, p_edges)
        summary = gm["summary"]
        nodes = gm["nodes"]
        pair_meta: dict[tuple[str, str], dict[str, Any]] = gm["pair_meta"]

        # Undirected pair weights for this period
        undir: Counter[tuple[str, str]] = Counter()
        for (u, v), info in pair_meta.items():
            a, b = (u, v) if u < v else (v, u)
            undir[(a, b)] += int(info["weight"])
        for pair, w in undir.items():
            pair_total_weight[pair] += w
            pair_period_weights[pair][pk] = w

        top_pairs = [
            {
                "member_a": a,
                "member_b": b,
                "weight": w,
                "a_to_b": int(pair_meta.get((a, b), {}).get("weight", 0)),
                "b_to_a": int(pair_meta.get((b, a), {}).get("weight", 0)),
            }
            for (a, b), w in sorted(undir.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))[:6]
        ]

        core_nodes = nodes[:8]
        for rank_idx, nd in enumerate(nodes, start=1):
            mk = str(nd["member_key"])
            member_total_pr[mk] += round(float(nd["pagerank"]) * 10_000)
            member_period_ranks[mk].append(
                {
                    "period": pk,
                    "rank": rank_idx,
                    "pagerank": nd["pagerank"],
                    "community_id": nd["community_id"],
                    "weighted_degree": int(nd["weighted_in_degree"])
                    + int(nd["weighted_out_degree"]),
                }
            )

        period_snapshots.append(
            {
                "period": pk,
                "covered_days": covered,
                "is_complete": covered == size,
                "node_count": summary["node_count"],
                "edge_count": summary["directed_edge_count"],
                "total_weight": summary["total_interaction_weight"],
                "density": summary["density"],
                "reciprocity": summary["reciprocity"],
                "community_count": summary["community_count"],
                "modularity": summary["modularity"],
                "core_members": [
                    {
                        "member_key": nd["member_key"],
                        "pagerank": nd["pagerank"],
                        "community_id": nd["community_id"],
                        "weighted_in": nd["weighted_in_degree"],
                        "weighted_out": nd["weighted_out_degree"],
                    }
                    for nd in core_nodes
                ],
                "communities": gm["communities"],
                "top_pairs": top_pairs,
            }
        )

    top_core_members = [mk for mk, _ in member_total_pr.most_common(10)]
    core_trajectories = [
        {"member_key": mk, "points": member_period_ranks[mk]} for mk in top_core_members
    ]

    top_global_pairs = [
        pair
        for pair, _ in sorted(
            pair_total_weight.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1])
        )[:10]
    ]
    pair_trajectories = [
        {
            "member_a": a,
            "member_b": b,
            "total_weight": pair_total_weight[(a, b)],
            "points": [
                {
                    "period": pk,
                    "weight": pair_period_weights[(a, b)].get(pk, 0),
                    # Months differ in length, so trends compare a daily rate.
                    "per_day": round(pair_period_weights[(a, b)].get(pk, 0) / period_days[pk], 4),
                }
                for pk in ordered_periods
            ],
        }
        for (a, b) in top_global_pairs
    ]

    return EvolutionResult(
        availability=AvailabilityStatus.OK,
        granularity=granularity,
        scope=scope,
        periods=period_snapshots,
        core_trajectories=core_trajectories,
        pair_trajectories=pair_trajectories,
        touched_months=months_present,
        complete_months=complete_months,
        window_days=None if use_months else window_days,
        excluded_partial_days=excluded_partial_days,
    )


def _latency_summary(latencies: list[int]) -> dict[str, Any]:
    if not latencies:
        return {"count": 0, "median_ms": None, "p25_ms": None, "p75_ms": None}
    ordered = sorted(latencies)
    n = len(ordered)
    med = float(statistics.median(ordered))
    p25 = float(ordered[max(0, (n - 1) // 4)])
    p75 = float(ordered[min(n - 1, (3 * (n - 1)) // 4)])
    return {
        "count": n,
        "median_ms": round(med, 1),
        "p25_ms": round(p25, 1),
        "p75_ms": round(p75, 1),
    }


def compute_pair_comparison_stats(
    member_a: str,
    member_b: str,
    valid_messages: Sequence[CanonicalMessage],
    tokens_per_msg: Sequence[Sequence[str]],
    edges: Sequence[InteractionEdge],
) -> dict[str, Any]:
    """Compute bidirectional @/reply stats, balance, latencies, shared topics, & sample msg_ids."""
    a_to_b = {"total": 0, "at": 0, "reply": 0, "both": 0}
    b_to_a = {"total": 0, "at": 0, "reply": 0, "both": 0}
    lat_a_to_b: list[int] = []
    lat_b_to_a: list[int] = []
    interaction_msg_ids: list[str] = []

    for e in edges:
        fm = str(e.from_member)
        tm = str(e.to_member)
        if fm == member_a and tm == member_b:
            bucket = a_to_b
            lat_list = lat_a_to_b
        elif fm == member_b and tm == member_a:
            bucket = b_to_a
            lat_list = lat_b_to_a
        else:
            continue

        bucket["total"] += 1
        if e.via_at:
            bucket["at"] += 1
        if e.via_reply:
            bucket["reply"] += 1
        if e.via_at and e.via_reply:
            bucket["both"] += 1
        if e.via_reply and e.latency_ms is not None and 0 <= e.latency_ms <= _MAX_LATENCY_MS:
            lat_list.append(e.latency_ms)
        interaction_msg_ids.append(str(e.msg_id))

    total = a_to_b["total"] + b_to_a["total"]
    hi = max(a_to_b["total"], b_to_a["total"])
    lo = min(a_to_b["total"], b_to_a["total"])
    balance = round(lo / hi, 4) if hi > 0 else 0.0
    direction_diff = a_to_b["total"] - b_to_a["total"]

    # Shared topic words between member_a and member_b
    tf_a: Counter[str] = Counter()
    tf_b: Counter[str] = Counter()
    for msg, toks in zip(valid_messages, tokens_per_msg, strict=True):
        mk = str(msg.member_key)
        if mk == member_a:
            tf_a.update(toks)
        elif mk == member_b:
            tf_b.update(toks)

    shared_keys = set(tf_a.keys()) & set(tf_b.keys())
    shared_topics = [
        {
            "term": term,
            "member_a_tf": tf_a[term],
            "member_b_tf": tf_b[term],
            "combined_tf": tf_a[term] + tf_b[term],
        }
        for term in sorted(
            shared_keys,
            key=lambda t: (-min(tf_a[t], tf_b[t]), -(tf_a[t] + tf_b[t]), t),
        )[:15]
    ]

    return {
        "member_a": member_a,
        "member_b": member_b,
        "total_interactions": total,
        "a_to_b": a_to_b,
        "b_to_a": b_to_a,
        "reciprocity_balance": balance,
        "direction_diff": direction_diff,
        "latency_a_replies_b": _latency_summary(lat_a_to_b),
        "latency_b_replies_a": _latency_summary(lat_b_to_a),
        "shared_topics": shared_topics,
        "interaction_msg_ids": interaction_msg_ids,
    }
