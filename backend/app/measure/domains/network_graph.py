"""Pure graph analytics helpers for M2.2 three-scope social networks (ADR-002).

Strictly in `measure/` layer: allowed `domain/`, `nlp/`, `networkx`; zero SQLite/IO/API.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

import networkx as nx

from app.domain.entities import CanonicalMessage, InteractionEdge
from app.domain.enums import (
    AvailabilityStatus,
    EvidenceTier,
    InteractionScope,
    MetricClass,
    MetricLayer,
)
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.domains.meme_repeat import (
    _PURE_PUNCT_RE,
    REPEAT_MAX_GAP_MS,
    REPEAT_MAX_INTERJECTIONS,
    REPEAT_MIN_COUNT,
    REPEAT_MIN_USERS,
    _norm_utterance,
)
from app.measure.registry import register_metric

LOUVAIN_SEED = 42
LOUVAIN_RESOLUTION = 1.0
LEXICAL_SIM_MIN_TOKENS = 5
LEXICAL_SIM_MIN_COSINE = 0.15


def _weighted_pagerank(
    g: nx.DiGraph[str],
    *,
    alpha: float = 0.85,
    max_iter: int = 200,
    tol: float = 1e-10,
) -> dict[str, float]:
    """Exact pure-Python weighted PageRank power iteration (zero numpy/scipy dependency)."""
    nodes = sorted(g.nodes())
    n = len(nodes)
    if n == 0:
        return {}
    rank: dict[str, float] = {u: 1.0 / n for u in nodes}
    out_weight: dict[str, float] = {
        u: float(sum(float(d.get("weight", 1.0)) for _, _, d in g.out_edges(u, data=True)))
        for u in nodes
    }
    dangling = [u for u in nodes if out_weight[u] <= 0.0]
    base = (1.0 - alpha) / n

    for _ in range(max_iter):
        dangling_sum = alpha * sum(rank[u] for u in dangling) / n
        nxt: dict[str, float] = {u: base + dangling_sum for u in nodes}
        for u in nodes:
            ow = out_weight[u]
            if ow <= 0.0:
                continue
            share = alpha * rank[u] / ow
            for _, v, data in g.out_edges(u, data=True):
                nxt[v] += share * float(data.get("weight", 1.0))
        diff = sum(abs(nxt[u] - rank[u]) for u in nodes)
        rank = nxt
        if diff < n * tol:
            break
    return rank


def build_directed_graph(
    nodes: Sequence[str],
    edges: Sequence[InteractionEdge],
) -> tuple[nx.DiGraph[str], dict[tuple[str, str], dict[str, Any]]]:
    """Build complete directed weighted graph retaining all 0-degree speaker nodes."""
    g: nx.DiGraph[str] = nx.DiGraph()
    for n in sorted(set(nodes)):
        g.add_node(n)

    pair_meta: dict[tuple[str, str], dict[str, Any]] = {}
    for e in edges:
        u = str(e.from_member)
        v = str(e.to_member)
        if u == v:
            continue
        if u not in g:
            g.add_node(u)
        if v not in g:
            g.add_node(v)
        key = (u, v)
        info = pair_meta.get(key)
        if info is None:
            info = {"weight": 0, "at": 0, "reply": 0, "both": 0, "sample_msg_ids": []}
            pair_meta[key] = info
        info["weight"] += 1
        if e.via_at:
            info["at"] += 1
        if e.via_reply:
            info["reply"] += 1
        if e.via_at and e.via_reply:
            info["both"] += 1
        if len(info["sample_msg_ids"]) < 5:
            info["sample_msg_ids"].append(str(e.msg_id))

    for (u, v), info in sorted(pair_meta.items()):
        g.add_edge(u, v, weight=int(info["weight"]))

    return g, pair_meta


def compute_full_graph_metrics(
    nodes: Sequence[str],
    edges: Sequence[InteractionEdge],
) -> dict[str, Any]:
    """Compute exact centrality, density, clustering, triangles, reciprocity, & Louvain (seed=42).

    Always runs on the COMPLETE graph retaining 0-degree speaker nodes so view-layer edge
    filtering never mutates any metric.
    """
    g, pair_meta = build_directed_graph(nodes, edges)
    n_nodes = g.number_of_nodes()
    n_directed_edges = g.number_of_edges()

    # Undirected projection preserving all nodes (for clustering, triangles, Louvain)
    ug: nx.Graph[str] = nx.Graph()
    for n in sorted(g.nodes()):
        ug.add_node(n)
    undir_weights: Counter[tuple[str, str]] = Counter()
    for (u, v), info in pair_meta.items():
        a, b = (u, v) if u < v else (v, u)
        undir_weights[(a, b)] += int(info["weight"])
    for (a, b), w in sorted(undir_weights.items()):
        ug.add_edge(a, b, weight=w)

    density = round(float(nx.density(g)), 6) if n_nodes >= 2 else 0.0
    avg_clustering = round(float(nx.average_clustering(ug)), 6) if n_nodes >= 1 else 0.0
    node_clustering: dict[str, float] = (
        {str(k): float(v) for k, v in nx.clustering(ug).items()} if n_nodes >= 1 else {}
    )
    tri_map: dict[str, int] = (
        {str(k): int(v) for k, v in nx.triangles(ug).items()} if n_nodes >= 1 else {}
    )
    closed_triangles = sum(tri_map.values()) // 3

    if n_nodes == 0:
        pagerank: dict[str, float] = {}
        betweenness: dict[str, float] = {}
        closeness: dict[str, float] = {}
    elif n_directed_edges == 0:
        uniform = 1.0 / n_nodes
        pagerank = {n: uniform for n in g.nodes()}
        betweenness = {n: 0.0 for n in g.nodes()}
        closeness = {n: 0.0 for n in g.nodes()}
    else:
        pagerank = _weighted_pagerank(g, alpha=0.85, tol=1e-10)
        betweenness = {
            str(k): float(v)
            for k, v in nx.betweenness_centrality(g, normalized=True, weight=None).items()
        }
        closeness = {
            str(k): float(v) for k, v in nx.closeness_centrality(g, wf_improved=True).items()
        }

    # Louvain communities on non-isolated subgraph with deterministic seed=42
    connected_nodes = [n for n in sorted(ug.nodes()) if ug.degree(n) > 0]
    community_of: dict[str, int | None] = {n: None for n in g.nodes()}
    communities_out: list[dict[str, Any]] = []
    modularity = 0.0
    if len(connected_nodes) >= 2 and ug.number_of_edges() > 0:
        sub_ug = ug.subgraph(connected_nodes).copy()
        raw_comms = nx.algorithms.community.louvain_communities(
            sub_ug,
            weight="weight",
            resolution=LOUVAIN_RESOLUTION,
            seed=LOUVAIN_SEED,
        )
        sorted_comms = sorted(
            (sorted(str(x) for x in c) for c in raw_comms),
            key=lambda members: (-len(members), members[0]),
        )
        modularity = round(
            float(nx.algorithms.community.modularity(sub_ug, sorted_comms, weight="weight")), 6
        )
        for cid, member_list in enumerate(sorted_comms):
            for mk in member_list:
                community_of[mk] = cid
            communities_out.append(
                {
                    "community_id": cid,
                    "size": len(member_list),
                    "members": member_list,
                }
            )

    # Reciprocity: fraction of directed edges that have a reverse edge
    recip_edges = sum(1 for (u, v) in pair_meta if (v, u) in pair_meta)
    reciprocity = round(recip_edges / n_directed_edges, 6) if n_directed_edges > 0 else 0.0

    # Per-node detailed metrics
    isolated_count = 0
    node_stats: list[dict[str, Any]] = []
    for mk in sorted(g.nodes()):
        in_deg = int(g.in_degree(mk))
        out_deg = int(g.out_degree(mk))
        w_in = int(g.in_degree(mk, weight="weight"))
        w_out = int(g.out_degree(mk, weight="weight"))
        is_iso = in_deg == 0 and out_deg == 0
        if is_iso:
            isolated_count += 1

        # Focus (outgoing concentration: max target weight / total outgoing weight)
        out_weights = [int(pair_meta[(mk, nbr)]["weight"]) for nbr in g.successors(mk)]
        focus = round(max(out_weights) / w_out, 4) if w_out > 0 and out_weights else 0.0

        # Bidirectional balance
        max_io = max(w_in, w_out)
        balance = round(min(w_in, w_out) / max_io, 4) if max_io > 0 else 0.0

        # Cross-community neighbor ratio (bridge indicator)
        my_comm = community_of[mk]
        nbrs = list(ug.neighbors(mk))
        cross_comm_nbrs = (
            sum(1 for nb in nbrs if community_of.get(nb) != my_comm) if my_comm is not None else 0
        )

        node_stats.append(
            {
                "member_key": mk,
                "in_degree": in_deg,
                "out_degree": out_deg,
                "weighted_in_degree": w_in,
                "weighted_out_degree": w_out,
                "distinct_partners": len(nbrs),
                "pagerank": round(pagerank.get(mk, 0.0), 6),
                "betweenness": round(betweenness.get(mk, 0.0), 6),
                "closeness": round(closeness.get(mk, 0.0), 6),
                "clustering": round(node_clustering.get(mk, 0.0), 6),
                "triangles": tri_map.get(mk, 0),
                "focus": focus,
                "balance": balance,
                "community_id": my_comm,
                "cross_community_partners": cross_comm_nbrs,
                "is_isolated": is_iso,
            }
        )

    node_stats.sort(
        key=lambda r: (
            -float(r["pagerank"]),
            -(int(r["weighted_in_degree"]) + int(r["weighted_out_degree"])),
            str(r["member_key"]),
        )
    )

    bridge_members = [
        {
            "member_key": r["member_key"],
            "betweenness": r["betweenness"],
            "cross_community_partners": r["cross_community_partners"],
            "community_id": r["community_id"],
        }
        for r in sorted(
            (n for n in node_stats if float(n["betweenness"]) > 0.0),
            key=lambda x: (
                -float(x["betweenness"]),
                -int(x["cross_community_partners"]),
                str(x["member_key"]),
            ),
        )[:10]
    ]

    return {
        "summary": {
            "node_count": n_nodes,
            "connected_node_count": len(connected_nodes),
            "isolated_node_count": isolated_count,
            "directed_edge_count": n_directed_edges,
            "undirected_pair_count": ug.number_of_edges(),
            "total_interaction_weight": sum(int(i["weight"]) for i in pair_meta.values()),
            "density": density,
            "avg_clustering": avg_clustering,
            "closed_triangles": closed_triangles,
            "reciprocity": reciprocity,
            "community_count": len(communities_out),
            "modularity": modularity,
            "louvain_seed": LOUVAIN_SEED,
            "louvain_resolution": LOUVAIN_RESOLUTION,
        },
        "nodes": node_stats,
        "communities": communities_out,
        "bridge_members": bridge_members,
        "pair_meta": pair_meta,
    }


def compute_repeat_faction_edges(
    valid_messages: Sequence[CanonicalMessage],
    allowed_members: set[str],
) -> list[dict[str, Any]]:
    """Build undirected common-repeat edges: 1 vote per chain."""
    active: dict[str, dict[str, Any]] = {}
    closed: list[dict[str, Any]] = []

    for msg in valid_messages:
        mk = str(msg.member_key)
        if mk not in allowed_members:
            continue
        norm = _norm_utterance(msg.clean_text) if msg.has_analyzable_text else ""

        to_close: list[str] = []
        for utt, st in active.items():
            if utt == norm and (msg.ts_ms - int(st["last_ts_ms"])) <= REPEAT_MAX_GAP_MS:
                continue
            st["interjections"] += 1
            if (
                st["interjections"] > REPEAT_MAX_INTERJECTIONS
                or (msg.ts_ms - int(st["last_ts_ms"])) > REPEAT_MAX_GAP_MS
            ):
                to_close.append(utt)
        for utt in to_close:
            closed.append(active.pop(utt))

        if norm and not _PURE_PUNCT_RE.match(norm):
            if norm in active:
                active[norm]["last_ts_ms"] = msg.ts_ms
                active[norm]["interjections"] = 0
                active[norm]["hits"].append((mk, str(msg.msg_id)))
            else:
                active[norm] = {
                    "last_ts_ms": msg.ts_ms,
                    "interjections": 0,
                    "hits": [(mk, str(msg.msg_id))],
                }

    closed.extend(active.values())

    pair_counts: Counter[tuple[str, str]] = Counter()
    pair_samples: dict[tuple[str, str], list[str]] = defaultdict(list)
    for ch in closed:
        hits: list[tuple[str, str]] = ch["hits"]
        if len(hits) < REPEAT_MIN_COUNT:
            continue
        participants = sorted({h[0] for h in hits})
        if len(participants) < REPEAT_MIN_USERS:
            continue
        anchor = hits[0][1]
        for i, a in enumerate(participants):
            for b in participants[i + 1 :]:
                pair_counts[(a, b)] += 1
                if len(pair_samples[(a, b)]) < 5:
                    pair_samples[(a, b)].append(anchor)

    return [
        {
            "source": a,
            "target": b,
            "weight": cnt,
            "directed": False,
            "sample_msg_ids": pair_samples[(a, b)],
        }
        for (a, b), cnt in sorted(pair_counts.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))
    ]


def compute_lexical_similarity_edges(
    valid_messages: Sequence[CanonicalMessage],
    tokens_per_msg: Sequence[Sequence[str]],
    allowed_members: set[str],
) -> list[dict[str, Any]]:
    """Build independent undirected word-similarity graph (cosine >= 0.15, min 5 tokens)."""
    member_tf: dict[str, Counter[str]] = defaultdict(Counter)
    for msg, toks in zip(valid_messages, tokens_per_msg, strict=True):
        mk = str(msg.member_key)
        if mk not in allowed_members or not toks:
            continue
        member_tf[mk].update(toks)

    eligible: list[str] = [
        mk
        for mk in sorted(member_tf.keys())
        if sum(member_tf[mk].values()) >= LEXICAL_SIM_MIN_TOKENS
    ]
    norms: dict[str, float] = {
        mk: math.sqrt(sum(c * c for c in member_tf[mk].values())) for mk in eligible
    }

    edges: list[dict[str, Any]] = []
    for i, m1 in enumerate(eligible):
        c1 = member_tf[m1]
        n1 = norms[m1]
        for m2 in eligible[i + 1 :]:
            c2 = member_tf[m2]
            n2 = norms[m2]
            if n1 <= 0.0 or n2 <= 0.0:
                continue
            small, big = (c1, c2) if len(c1) <= len(c2) else (c2, c1)
            dot = sum(cnt * big[w] for w, cnt in small.items() if w in big)
            if dot <= 0:
                continue
            sim = dot / (n1 * n2)
            if sim >= LEXICAL_SIM_MIN_COSINE:
                shared = sorted(
                    (w for w in small if w in big),
                    key=lambda w: (-min(c1[w], c2[w]), w),
                )[:5]
                edges.append(
                    {
                        "source": m1,
                        "target": m2,
                        "weight": round(sim, 4),
                        "directed": False,
                        "shared_terms": shared,
                        "sample_msg_ids": [],
                    }
                )

    edges.sort(key=lambda e: (-float(e["weight"]), str(e["source"]), str(e["target"])))
    return edges


def filter_edges_by_scope(
    edges: list[dict[str, Any]],
    scope: InteractionScope,
    confirmed_bots: set[str],
) -> list[dict[str, Any]]:
    """Enforce strict scope semantics on undirected derived layers (repeat / lexical_sim)."""
    if scope == InteractionScope.BOT_HUMAN:
        return [
            e
            for e in edges
            if (str(e["source"]) in confirmed_bots) != (str(e["target"]) in confirmed_bots)
        ]
    if scope == InteractionScope.BOT_BOT:
        return [
            e
            for e in edges
            if (str(e["source"]) in confirmed_bots) and (str(e["target"]) in confirmed_bots)
        ]
    if scope == InteractionScope.HUMAN_ONLY:
        return [
            e
            for e in edges
            if (str(e["source"]) not in confirmed_bots) and (str(e["target"]) not in confirmed_bots)
        ]
    return edges


@register_metric(
    metric_id="social.lexical_sim",
    domain="social",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    depends_on_lexicon=True,
    min_sample=2,
    evidence_tier=EvidenceTier.ALGORITHMIC_INFERENCE,
    algorithm_version="2.2.0",
)
def compute_social_lexical_sim(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Independent lexicon-dependent word-similarity edge layer decoupled from social.network."""
    valid = ctx.valid_messages()
    scope = ctx.filters.interaction_scope
    speakers = {str(m.member_key) for m in valid}
    confirmed_bots = {str(m.member_key) for m in ctx.members() if m.is_bot_confirmed}
    if scope == InteractionScope.HUMAN_ONLY:
        allowed = speakers - confirmed_bots
    elif scope == InteractionScope.BOT_BOT:
        allowed = speakers & confirmed_bots
    else:
        allowed = speakers

    raw_edges = compute_lexical_similarity_edges(valid, ctx.analyzed_tokens(), allowed)
    edges = filter_edges_by_scope(raw_edges, scope, confirmed_bots)
    avail = AvailabilityStatus.OK if edges else AvailabilityStatus.VALID_ZERO
    return MetricResult(
        metric_id="social.lexical_sim",
        availability=avail,
        data={"scope": scope.value, "edges": edges},
        denominators={"speaker_nodes": len(allowed), "lexical_edges": len(edges)},
    )
