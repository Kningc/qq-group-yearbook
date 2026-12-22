"""M2.2 L2 social network, relationship dynamics, and cross.bot_human metrics (ADR-002)."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from app.domain.enums import (
    AvailabilityStatus,
    EvidenceTier,
    InteractionScope,
    MetricClass,
    MetricLayer,
)
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.domains.network_graph import (
    compute_full_graph_metrics,
    compute_repeat_faction_edges,
    filter_edges_by_scope,
)
from app.measure.registry import register_metric

_ALG_VER = "2.2.0"
_IGNORE_WINDOW_MS = 30 * 60 * 1000  # 30 minutes


def _scope_speakers(ctx: FactMeasureContext, scope: InteractionScope) -> list[str]:
    valid = ctx.valid_messages()
    speakers = {str(m.member_key) for m in valid}
    confirmed_bots = {str(m.member_key) for m in ctx.members() if m.is_bot_confirmed}
    if scope == InteractionScope.HUMAN_ONLY:
        return sorted(speakers - confirmed_bots)
    if scope == InteractionScope.BOT_BOT:
        return sorted(speakers & confirmed_bots)
    return sorted(speakers)


@register_metric(
    metric_id="social.network",
    domain="social",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    min_sample=3,
    evidence_tier=EvidenceTier.ALGORITHMIC_INFERENCE,
    algorithm_version=_ALG_VER,
)
def compute_social_network(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Full-graph centrality/Louvain(seed=42)/density/clustering + 6 separate edge layers."""
    valid = ctx.valid_messages()
    scope = ctx.filters.interaction_scope

    edges_all = ctx.interactions(InteractionScope.ALL)
    edges_human = ctx.interactions(InteractionScope.HUMAN_ONLY)
    edges_bh = ctx.interactions(InteractionScope.BOT_HUMAN)
    edges_bb = ctx.interactions(InteractionScope.BOT_BOT)
    partition = {
        "all": len(edges_all),
        "human_only": len(edges_human),
        "bot_human": len(edges_bh),
        "bot_bot": len(edges_bb),
    }
    reconciliation_ok = partition["all"] == (
        partition["human_only"] + partition["bot_human"] + partition["bot_bot"]
    )

    scope_edges = {
        InteractionScope.ALL: edges_all,
        InteractionScope.HUMAN_ONLY: edges_human,
        InteractionScope.BOT_HUMAN: edges_bh,
        InteractionScope.BOT_BOT: edges_bb,
    }[scope]

    nodes = _scope_speakers(ctx, scope)
    allowed_set = set(nodes)
    full_metrics = compute_full_graph_metrics(nodes, scope_edges)
    pair_meta: dict[tuple[str, str], dict[str, Any]] = full_metrics.pop("pair_meta")

    # Layer 1: merged directed edges
    merged_edges = [
        {
            "source": u,
            "target": v,
            "weight": int(info["weight"]),
            "at_weight": int(info["at"]),
            "reply_weight": int(info["reply"]),
            "directed": True,
            "sample_msg_ids": list(info["sample_msg_ids"]),
        }
        for (u, v), info in sorted(
            pair_meta.items(), key=lambda kv: (-int(kv[1]["weight"]), kv[0][0], kv[0][1])
        )
    ]

    # Layer 2 & 3: @ and reply directed edges
    at_edges = [
        {
            "source": u,
            "target": v,
            "weight": int(info["at"]),
            "directed": True,
            "sample_msg_ids": list(info["sample_msg_ids"]),
        }
        for (u, v), info in sorted(
            pair_meta.items(), key=lambda kv: (-int(kv[1]["at"]), kv[0][0], kv[0][1])
        )
        if int(info["at"]) > 0
    ]
    reply_edges = [
        {
            "source": u,
            "target": v,
            "weight": int(info["reply"]),
            "directed": True,
            "sample_msg_ids": list(info["sample_msg_ids"]),
        }
        for (u, v), info in sorted(
            pair_meta.items(), key=lambda kv: (-int(kv[1]["reply"]), kv[0][0], kv[0][1])
        )
        if int(info["reply"]) > 0
    ]

    # Layer 4: mutual undirected edges (both u->v and v->u exist)
    seen_undir: set[tuple[str, str]] = set()
    mutual_edges: list[dict[str, Any]] = []
    for u, v in pair_meta:
        a, b = (u, v) if u < v else (v, u)
        if (a, b) in seen_undir:
            continue
        seen_undir.add((a, b))
        w_ab = int(pair_meta.get((a, b), {}).get("weight", 0))
        w_ba = int(pair_meta.get((b, a), {}).get("weight", 0))
        if w_ab > 0 and w_ba > 0:
            samples = (
                list(pair_meta[(a, b)]["sample_msg_ids"])[:3]
                + list(pair_meta[(b, a)]["sample_msg_ids"])[:3]
            )
            mutual_edges.append(
                {
                    "source": a,
                    "target": b,
                    "weight": w_ab + w_ba,
                    "a_to_b": w_ab,
                    "b_to_a": w_ba,
                    "balance": round(min(w_ab, w_ba) / max(w_ab, w_ba), 4),
                    "directed": False,
                    "sample_msg_ids": samples[:5],
                }
            )
    mutual_edges.sort(key=lambda e: (-int(e["weight"]), str(e["source"]), str(e["target"])))

    # Layer 5: common repeats (strictly respecting scope cross-edge semantics)
    confirmed_bots = {str(m.member_key) for m in ctx.members() if m.is_bot_confirmed}
    repeat_edges = filter_edges_by_scope(
        compute_repeat_faction_edges(valid, allowed_set),
        scope,
        confirmed_bots,
    )

    avail = (
        AvailabilityStatus.OK
        if len(scope_edges) >= 3
        else (
            AvailabilityStatus.VALID_ZERO
            if len(scope_edges) == 0 and len(nodes) > 0
            else AvailabilityStatus.INSUFFICIENT_SAMPLE
        )
    )

    return MetricResult(
        metric_id="social.network",
        availability=avail,
        data={
            "scope": scope.value,
            "partition": partition,
            "reconciliation_ok": reconciliation_ok,
            **full_metrics,
            "layers": {
                "merged": merged_edges,
                "at": at_edges,
                "reply": reply_edges,
                "mutual": mutual_edges,
                "repeat": repeat_edges,
            },
        },
        denominators={"speaker_nodes": len(nodes), "explicit_edges": len(scope_edges)},
        diagnostic_reason=(
            None if avail == AvailabilityStatus.OK else "当前范围有效明确互动边不足 3 条"
        ),
    )


@register_metric(
    metric_id="rel.dynamics",
    domain="rel",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
    algorithm_version=_ALG_VER,
)
def compute_rel_dynamics(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Ignored @, consecutive reply chains, self-replies, reply share, mutual & one-way pairs."""
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="rel.dynamics",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    scope = ctx.filters.interaction_scope
    allowed = set(_scope_speakers(ctx, scope))
    edges = ctx.interactions(scope)

    # Build msg_id -> author lookup inside dataset for self-reply detection
    msg_author: dict[str, str] = {str(m.msg_id): str(m.member_key) for m in valid}
    msg_counts: Counter[str] = Counter()
    reply_msg_counts: Counter[str] = Counter()
    self_reply_counts: Counter[str] = Counter()

    # Ignored @ tracking (distinguishing 'target spoke' vs 'target explicitly replied')
    at_recv_total: Counter[str] = Counter()
    at_spoke_cnt: Counter[str] = Counter()
    at_replied_cnt: Counter[str] = Counter()

    # Consecutive reply chains to same target
    prev_reply_target: dict[str, tuple[str, int]] = {}
    chain_counts: Counter[tuple[str, str]] = Counter()
    longest_chain_by_pair: dict[tuple[str, str], int] = defaultdict(int)

    n = len(valid)
    for idx, msg in enumerate(valid):
        mk = str(msg.member_key)
        if mk not in allowed:
            continue
        msg_counts[mk] += 1

        if msg.reply_to_msg_id is not None:
            reply_msg_counts[mk] += 1
            ref_id = str(msg.reply_to_msg_id)
            target_mk = msg_author.get(ref_id)
            if target_mk is None:
                ref_msg = ctx.dataset_view.get_message(msg.reply_to_msg_id)
                if ref_msg is not None:
                    target_mk = str(ref_msg.member_key)
            if target_mk == mk:
                self_reply_counts[mk] += 1
            elif target_mk is not None and target_mk in allowed:
                prev = prev_reply_target.get(mk)
                if prev is not None and prev[0] == target_mk:
                    run_len = prev[1] + 1
                    prev_reply_target[mk] = (target_mk, run_len)
                    if run_len == 2:
                        chain_counts[(mk, target_mk)] += 1
                    if run_len > longest_chain_by_pair[(mk, target_mk)]:
                        longest_chain_by_pair[(mk, target_mk)] = run_len
                else:
                    prev_reply_target[mk] = (target_mk, 1)

        # Check @ mentions in this message
        targets = [str(t) for t in msg.at_member_keys if str(t) != mk and str(t) in allowed]
        for tgt in targets:
            at_recv_total[tgt] += 1
            spoke = False
            replied = False
            for j in range(idx + 1, min(n, idx + 41)):
                nxt = valid[j]
                if nxt.ts_ms - msg.ts_ms > _IGNORE_WINDOW_MS:
                    break
                if str(nxt.member_key) == tgt:
                    spoke = True
                    if nxt.reply_to_msg_id == msg.msg_id or mk in {
                        str(x) for x in nxt.at_member_keys
                    }:
                        replied = True
                        break
            if spoke:
                at_spoke_cnt[tgt] += 1
            if replied:
                at_replied_cnt[tgt] += 1

    # Mutual pairs vs strongly one-way pairs
    dir_counts: Counter[tuple[str, str]] = Counter()
    for e in edges:
        dir_counts[(str(e.from_member), str(e.to_member))] += 1

    closest: list[dict[str, Any]] = []
    one_arrow: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for u, v in dir_counts:
        a, b = (u, v) if u < v else (v, u)
        if (a, b) in seen_pairs:
            continue
        seen_pairs.add((a, b))
        ab = dir_counts[(a, b)]
        ba = dir_counts[(b, a)]
        tot = ab + ba
        hi = max(ab, ba)
        lo = min(ab, ba)
        bal = round(lo / hi, 4) if hi > 0 else 0.0
        if ab > 0 and ba > 0:
            closest.append(
                {
                    "member_a": a,
                    "member_b": b,
                    "total": tot,
                    "a_to_b": ab,
                    "b_to_a": ba,
                    "balance": bal,
                    "direction_diff": abs(ab - ba),
                }
            )
        if hi >= 2 and bal <= 0.25:
            src, dst = (a, b) if ab >= ba else (b, a)
            one_arrow.append(
                {
                    "from_member": src,
                    "to_member": dst,
                    "forward_count": hi,
                    "reverse_count": lo,
                    "direction_diff": hi - lo,
                    "balance": bal,
                }
            )

    closest.sort(
        key=lambda r: (
            -int(r["total"]),
            -float(r["balance"]),
            str(r["member_a"]),
            str(r["member_b"]),
        )
    )
    one_arrow.sort(
        key=lambda r: (
            -int(r["direction_diff"]),
            -int(r["forward_count"]),
            str(r["from_member"]),
            str(r["to_member"]),
        )
    )

    ignored_stats = [
        {
            "member_key": mk,
            "at_received": tot,
            "spoke_within_30m": at_spoke_cnt[mk],
            "explicit_replied_within_30m": at_replied_cnt[mk],
            "unanswered_rate": round((tot - at_spoke_cnt[mk]) / tot, 4),
        }
        for mk, tot in sorted(at_recv_total.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    reply_tendency = [
        {
            "member_key": mk,
            "valid_messages": cnt,
            "reply_messages": reply_msg_counts[mk],
            "reply_ratio": round(reply_msg_counts[mk] / cnt, 4),
            "self_reply_count": self_reply_counts[mk],
        }
        for mk, cnt in sorted(msg_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    chains_out = [
        {
            "from_member": u,
            "to_member": v,
            "chain_events": cnt,
            "max_consecutive": longest_chain_by_pair[(u, v)],
        }
        for (u, v), cnt in sorted(chain_counts.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))
    ]

    return MetricResult(
        metric_id="rel.dynamics",
        availability=AvailabilityStatus.OK,
        data={
            "scope": scope.value,
            "closest": closest[:15],
            "one_arrow": one_arrow[:15],
            "ignored": ignored_stats[:20],
            "chains": chains_out[:15],
            "reply_tendency": reply_tendency[:25],
            "total_self_replies": sum(self_reply_counts.values()),
        },
        denominators={"valid_message_count": len(valid), "explicit_edges": len(edges)},
    )


@register_metric(
    metric_id="cross.bot_human",
    domain="cross",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
    algorithm_version=_ALG_VER,
)
def compute_cross_bot_human(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Dedicated human <-> confirmed-bot interaction breakdown reconciled with 4-way partition."""
    confirmed_bots = sorted(str(m.member_key) for m in ctx.members() if m.is_bot_confirmed)
    edges_all = ctx.interactions(InteractionScope.ALL)
    edges_human = ctx.interactions(InteractionScope.HUMAN_ONLY)
    edges_bh = ctx.interactions(InteractionScope.BOT_HUMAN)
    edges_bb = ctx.interactions(InteractionScope.BOT_BOT)

    partition = {
        "all": len(edges_all),
        "human_only": len(edges_human),
        "bot_human": len(edges_bh),
        "bot_bot": len(edges_bb),
    }

    if not confirmed_bots:
        return MetricResult(
            metric_id="cross.bot_human",
            availability=AvailabilityStatus.VALID_ZERO,
            data={
                "confirmed_bots": [],
                "partition": partition,
                "reconciliation_ok": True,
                "bot_human_edge_count": 0,
                "human_to_bot_count": 0,
                "bot_to_human_count": 0,
                "top_humans_interacting_with_bots": [],
                "per_bot": [],
            },
            diagnostic_reason="当前群尚未确认任何机器人账号",
        )

    bot_set = set(confirmed_bots)
    h_to_b = 0
    b_to_h = 0
    human_counts: Counter[str] = Counter()
    bot_recv: Counter[str] = Counter()
    bot_sent: Counter[str] = Counter()

    for e in edges_bh:
        fm = str(e.from_member)
        tm = str(e.to_member)
        if fm in bot_set:
            b_to_h += 1
            bot_sent[fm] += 1
            human_counts[tm] += 1
        else:
            h_to_b += 1
            bot_recv[tm] += 1
            human_counts[fm] += 1

    per_bot = [
        {
            "bot_member_key": b,
            "received_from_humans": bot_recv[b],
            "sent_to_humans": bot_sent[b],
            "total_bot_human": bot_recv[b] + bot_sent[b],
        }
        for b in confirmed_bots
    ]
    top_humans = [
        {"member_key": mk, "bot_human_interactions": cnt}
        for mk, cnt in sorted(human_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    ]

    avail = AvailabilityStatus.OK if edges_bh else AvailabilityStatus.VALID_ZERO
    return MetricResult(
        metric_id="cross.bot_human",
        availability=avail,
        data={
            "confirmed_bots": confirmed_bots,
            "partition": partition,
            "reconciliation_ok": partition["all"]
            == (partition["human_only"] + partition["bot_human"] + partition["bot_bot"]),
            "bot_human_edge_count": len(edges_bh),
            "human_to_bot_count": h_to_b,
            "bot_to_human_count": b_to_h,
            "top_humans_interacting_with_bots": top_humans,
            "per_bot": per_bot,
        },
        denominators={"all_edges": partition["all"], "confirmed_bot_count": len(confirmed_bots)},
    )
