"""Explicit interaction L1 metrics: @ / reply channels, deduplication, and 4-way reconciliation."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from app.domain.enums import (
    AvailabilityStatus,
    ElementType,
    EvidenceTier,
    InteractionScope,
    MetricClass,
    MetricLayer,
)
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric


@register_metric(
    metric_id="social.interactions",
    domain="social",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_social_interactions(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Channel-split & deduplicated explicit interactions with strict four-way reconciliation."""
    valid = ctx.valid_messages()
    msg_ts_map = {m.msg_id: m.ts_ms for m in valid}

    # Always compute all four partitions to verify identity: all = human_only + bot_human + bot_bot
    edges_all = ctx.interactions(InteractionScope.ALL)
    edges_human = ctx.interactions(InteractionScope.HUMAN_ONLY)
    edges_bot_human = ctx.interactions(InteractionScope.BOT_HUMAN)
    edges_bot_bot = ctx.interactions(InteractionScope.BOT_BOT)

    partition = {
        "all": len(edges_all),
        "human_only": len(edges_human),
        "bot_human": len(edges_bot_human),
        "bot_bot": len(edges_bot_bot),
    }
    reconciliation_ok = partition["all"] == (
        partition["human_only"] + partition["bot_human"] + partition["bot_bot"]
    )

    active_scope = ctx.filters.interaction_scope
    scope_map = {
        InteractionScope.ALL: edges_all,
        InteractionScope.HUMAN_ONLY: edges_human,
        InteractionScope.BOT_HUMAN: edges_bot_human,
        InteractionScope.BOT_BOT: edges_bot_bot,
    }
    active_edges = scope_map[active_scope]

    at_edges = 0
    reply_edges = 0
    both_edges = 0
    cross_window_edges = 0

    sent_counts: Counter[str] = Counter()
    recv_counts: Counter[str] = Counter()
    at_sent: Counter[str] = Counter()
    reply_sent: Counter[str] = Counter()
    directed_pairs: Counter[tuple[str, str]] = Counter()
    pair_first_ts: dict[tuple[str, str], int] = {}
    sender_first_ts: dict[str, int] = {}
    recv_first_ts: dict[str, int] = {}
    active_nodes: set[str] = set()

    for e in active_edges:
        ts = msg_ts_map.get(e.msg_id, 0)
        fm = str(e.from_member)
        tm = str(e.to_member)
        active_nodes.add(fm)
        active_nodes.add(tm)

        if e.via_at:
            at_edges += 1
            at_sent[fm] += 1
        if e.via_reply:
            reply_edges += 1
            reply_sent[fm] += 1
        if e.via_at and e.via_reply:
            both_edges += 1
        if e.cross_window:
            cross_window_edges += 1

        sent_counts[fm] += 1
        recv_counts[tm] += 1
        sender_first_ts[fm] = min(sender_first_ts.get(fm, ts), ts)
        recv_first_ts[tm] = min(recv_first_ts.get(tm, ts), ts)

        pair = (fm, tm)
        directed_pairs[pair] += 1
        pair_first_ts[pair] = min(pair_first_ts.get(pair, ts), ts)

    # Undirected mutual pairs
    undirected_totals: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    undirected_first_ts: dict[tuple[str, str], int] = {}
    for (u, v), cnt in directed_pairs.items():
        a, b = (u, v) if u < v else (v, u)
        ts = pair_first_ts[(u, v)]
        if (u, v) == (a, b):
            undirected_totals[(a, b)][0] += cnt
        else:
            undirected_totals[(a, b)][1] += cnt
        undirected_totals[(a, b)][2] += cnt
        undirected_first_ts[(a, b)] = min(undirected_first_ts.get((a, b), ts), ts)

    ranked_senders: Any = rank_candidates(
        [
            RankCandidate[dict[str, Any]](
                canonical_key=mk,
                primary_value=float(cnt),
                first_ts_ms=sender_first_ts[mk],
                payload={"member_key": mk, "at": at_sent[mk], "reply": reply_sent[mk]},
            )
            for mk, cnt in sent_counts.items()
        ],
        top_n=15,
    )
    ranked_receivers: Any = rank_candidates(
        [
            RankCandidate[dict[str, Any]](
                canonical_key=mk,
                primary_value=float(cnt),
                first_ts_ms=recv_first_ts[mk],
                payload={"member_key": mk},
            )
            for mk, cnt in recv_counts.items()
        ],
        top_n=15,
    )
    ranked_directed: Any = rank_candidates(
        [
            RankCandidate[dict[str, Any]](
                canonical_key=f"{u}->{v}",
                primary_value=float(cnt),
                first_ts_ms=pair_first_ts[(u, v)],
                payload={"from_member": u, "to_member": v},
            )
            for (u, v), cnt in directed_pairs.items()
        ],
        top_n=15,
    )
    ranked_mutual: Any = rank_candidates(
        [
            RankCandidate[dict[str, Any]](
                canonical_key=f"{a}<->{b}",
                primary_value=float(vals[2]),
                first_ts_ms=undirected_first_ts[(a, b)],
                payload={
                    "member_a": a,
                    "member_b": b,
                    "a_to_b": vals[0],
                    "b_to_a": vals[1],
                    "balance": round(min(vals[0], vals[1]) / max(vals[0], vals[1]), 4)
                    if max(vals[0], vals[1]) > 0
                    else 0.0,
                },
            )
            for (a, b), vals in undirected_totals.items()
        ],
        top_n=15,
    )

    # Auxiliary social counts (forwards, links, @all)
    at_all_msgs = sum(1 for m in valid if m.has_at_all)
    link_msgs = sum(1 for m in valid if bool(m.urls))
    forward_packs = 0
    forward_inner_msgs = 0
    for m in valid:
        for elem in m.elements:
            if elem.elem_type == ElementType.FORWARD:
                forward_packs += 1
                forward_inner_msgs += elem.forward_message_count or 0

    speakers = {str(m.member_key) for m in valid}
    confirmed_bots = {str(m.member_key) for m in ctx.members() if m.is_bot_confirmed}
    scope_speakers = (
        speakers - confirmed_bots if active_scope == InteractionScope.HUMAN_ONLY else speakers
    )

    avail = AvailabilityStatus.OK if len(active_edges) > 0 else AvailabilityStatus.VALID_ZERO

    return MetricResult(
        metric_id="social.interactions",
        availability=avail,
        data={
            "scope": active_scope.value,
            "partition": partition,
            "reconciliation_ok": reconciliation_ok,
            "confirmed_bot_count": len(confirmed_bots),
            "total_edges": len(active_edges),
            "at_edge_count": at_edges,
            "reply_edge_count": reply_edges,
            "both_at_and_reply_count": both_edges,
            "cross_window_reply_count": cross_window_edges,
            "active_nodes_in_edges": len(active_nodes),
            "total_speaker_nodes": len(scope_speakers),
            "directed_pair_count": len(directed_pairs),
            "at_all_message_count": at_all_msgs,
            "link_message_count": link_msgs,
            "forward_pack_count": forward_packs,
            "forward_inner_msg_count": forward_inner_msgs,
            "top_senders": [
                {
                    "rank": item.rank,
                    "member_key": item.canonical_key,
                    "count": int(item.primary_value),
                    "at_count": int(item.payload["at"]),
                    "reply_count": int(item.payload["reply"]),
                    "is_tied": item.is_tied,
                }
                for item in ranked_senders.items
            ],
            "top_receivers": [
                {
                    "rank": item.rank,
                    "member_key": item.canonical_key,
                    "count": int(item.primary_value),
                    "is_tied": item.is_tied,
                }
                for item in ranked_receivers.items
            ],
            "top_directed_pairs": [
                {
                    "rank": item.rank,
                    "from_member": item.payload["from_member"],
                    "to_member": item.payload["to_member"],
                    "count": int(item.primary_value),
                    "is_tied": item.is_tied,
                }
                for item in ranked_directed.items
            ],
            "top_mutual_pairs": [
                {
                    "rank": item.rank,
                    "member_a": item.payload["member_a"],
                    "member_b": item.payload["member_b"],
                    "total": int(item.primary_value),
                    "a_to_b": int(item.payload["a_to_b"]),
                    "b_to_a": int(item.payload["b_to_a"]),
                    "balance": float(item.payload["balance"]),
                    "is_tied": item.is_tied,
                }
                for item in ranked_mutual.items
            ],
        },
        denominators={
            "valid_message_count": len(valid),
            "all_edges": partition["all"],
            "confirmed_bot_count": len(confirmed_bots),
        },
    )
