"""M2.3 Topic Relay engine: hard reply trees + TF-IDF & time-decay soft candidate edges (ADR-003).

Pure `nlp/` layer: zero SQLite/IO/API imports.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.entities import CanonicalMessage
from app.domain.enums import EvidenceTier

RELAY_MAX_LOOKBACK_K = 30
RELAY_MAX_WINDOW_MS = 600_000  # 10 minutes
RELAY_DECAY_TAU_MS = 240_000  # 4 minutes
RELAY_MIN_CONFIDENCE = 0.15
RELAY_SELF_CONT_MIN_COS = 0.35


@dataclass(frozen=True)
class RelayEdge:
    """Directed conversational edge from child message -> parent message."""

    edge_id: str
    from_msg_id: str
    to_msg_id: str
    from_member: str
    to_member: str
    edge_kind: str  # "hard_reply" | "soft_relay"
    evidence_tier: EvidenceTier
    confidence: float
    time_delta_ms: int
    matched_terms: tuple[str, ...]


@dataclass(frozen=True)
class ParallelThread:
    """Decomposed parallel conversation thread inside an event/window."""

    thread_id: str
    root_msg_id: str
    msg_ids: tuple[str, ...]
    participants: tuple[str, ...]
    top_terms: tuple[str, ...]
    start_ts_ms: int
    end_ts_ms: int
    hard_edge_count: int
    soft_edge_count: int
    max_reply_depth: int


@dataclass(frozen=True)
class TopicRelayResult:
    """Complete hard+soft relay graph and decomposed parallel threads."""

    edges: list[RelayEdge]
    threads: list[ParallelThread]
    uncertain_msg_ids: list[str]
    max_hard_reply_depth: int


def build_topic_relay(
    messages: Sequence[CanonicalMessage],
    tokens_per_msg: Sequence[Sequence[str]],
    *,
    excluded_edge_ids: set[str] | None = None,
    max_lookback_k: int = RELAY_MAX_LOOKBACK_K,
    max_window_ms: int = RELAY_MAX_WINDOW_MS,
    decay_tau_ms: int = RELAY_DECAY_TAU_MS,
    min_confidence: float = RELAY_MIN_CONFIDENCE,
) -> TopicRelayResult:
    """Link explicit replies first, then infer soft candidate relay edges & split threads."""
    n = len(messages)
    if n == 0:
        return TopicRelayResult(edges=[], threads=[], uncertain_msg_ids=[], max_hard_reply_depth=0)

    excluded = excluded_edge_ids or set()
    msg_index: dict[str, int] = {str(m.msg_id): i for i, m in enumerate(messages)}

    # Precompute window-local IDF for content tokens
    df: Counter[str] = Counter()
    for toks in tokens_per_msg:
        for t in set(toks):
            df[t] += 1
    idf: dict[str, float] = {t: math.log((n + 1.0) / (c + 1.0)) + 1.0 for t, c in df.items()}

    tfidf_vecs: list[dict[str, float]] = []
    tfidf_norms: list[float] = []
    for toks in tokens_per_msg:
        if not toks:
            tfidf_vecs.append({})
            tfidf_norms.append(0.0)
            continue
        tf = Counter(toks)
        vec = {t: (1.0 + math.log(cnt)) * idf[t] for t, cnt in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values()))
        tfidf_vecs.append(vec)
        tfidf_norms.append(norm)

    edges: list[RelayEdge] = []
    has_hard_parent: set[int] = set()
    hard_parent_of: dict[int, int] = {}

    # Step 1: Hard explicit reply edges inside the window
    for idx, msg in enumerate(messages):
        if msg.reply_to_msg_id is None:
            continue
        ref_idx = msg_index.get(str(msg.reply_to_msg_id))
        if ref_idx is None or ref_idx == idx:
            continue
        ref_msg = messages[ref_idx]
        delta_ms = max(0, msg.ts_ms - ref_msg.ts_ms)
        edge_id = f"hard:{msg.msg_id}->{ref_msg.msg_id}"
        edges.append(
            RelayEdge(
                edge_id=edge_id,
                from_msg_id=str(msg.msg_id),
                to_msg_id=str(ref_msg.msg_id),
                from_member=str(msg.member_key),
                to_member=str(ref_msg.member_key),
                edge_kind="hard_reply",
                evidence_tier=EvidenceTier.RECORDED_FACT,
                confidence=1.0,
                time_delta_ms=delta_ms,
                matched_terms=(),
            )
        )
        has_hard_parent.add(idx)
        hard_parent_of[idx] = ref_idx

    # Compute maximum hard-reply depth
    depth_memo: dict[int, int] = {}

    def _hard_depth(i: int, seen: set[int]) -> int:
        if i in depth_memo:
            return depth_memo[i]
        p = hard_parent_of.get(i)
        if p is None or p in seen:
            depth_memo[i] = 0
            return 0
        seen.add(i)
        d = 1 + _hard_depth(p, seen)
        depth_memo[i] = d
        return d

    max_hard_depth = max((_hard_depth(i, set()) for i in range(n)), default=0)

    # Step 2: Candidate soft edges via shared content-word TF-IDF cosine * exp(-dt / tau)
    for idx in range(1, n):
        if idx in has_hard_parent:
            continue
        vec_i = tfidf_vecs[idx]
        norm_i = tfidf_norms[idx]
        if not vec_i or norm_i <= 0.0:
            continue

        msg_i = messages[idx]
        best_score = 0.0
        best_prev = -1
        best_terms: tuple[str, ...] = ()
        best_delta = 0

        low = max(0, idx - max_lookback_k)
        for prev_idx in range(idx - 1, low - 1, -1):
            prev_msg = messages[prev_idx]
            delta_ms = msg_i.ts_ms - prev_msg.ts_ms
            if delta_ms > max_window_ms:
                break
            if delta_ms < 0:
                continue

            vec_p = tfidf_vecs[prev_idx]
            norm_p = tfidf_norms[prev_idx]
            if not vec_p or norm_p <= 0.0:
                continue

            shared = [t for t in vec_i if t in vec_p]
            if not shared:
                continue

            dot = sum(vec_i[t] * vec_p[t] for t in shared)
            cos = dot / (norm_i * norm_p)
            # Same-speaker continuation only allowed across intervening messages with high overlap
            if prev_msg.member_key == msg_i.member_key and (
                idx - prev_idx < 2 or cos < RELAY_SELF_CONT_MIN_COS
            ):
                continue
            decay = math.exp(-delta_ms / max(1.0, float(decay_tau_ms)))
            score = cos * decay
            if score > best_score:
                best_score = score
                best_prev = prev_idx
                best_terms = tuple(sorted(shared, key=lambda t: (-vec_i[t] * vec_p[t], t))[:5])
                best_delta = delta_ms

        if best_prev >= 0 and best_score >= min_confidence:
            prev_msg = messages[best_prev]
            edge_id = f"soft:{msg_i.msg_id}->{prev_msg.msg_id}"
            if edge_id in excluded:
                continue
            edges.append(
                RelayEdge(
                    edge_id=edge_id,
                    from_msg_id=str(msg_i.msg_id),
                    to_msg_id=str(prev_msg.msg_id),
                    from_member=str(msg_i.member_key),
                    to_member=str(prev_msg.member_key),
                    edge_kind="soft_relay",
                    evidence_tier=EvidenceTier.ALGORITHMIC_INFERENCE,
                    confidence=round(best_score, 4),
                    time_delta_ms=best_delta,
                    matched_terms=best_terms,
                )
            )

    # Step 3: Decompose into parallel discussion threads via union-find on accepted edges
    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for e in edges:
        u = msg_index[e.from_msg_id]
        v = msg_index[e.to_msg_id]
        _union(u, v)

    comps: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        comps[_find(i)].append(i)

    edge_by_comp: dict[int, list[RelayEdge]] = defaultdict(list)
    for e in edges:
        edge_by_comp[_find(msg_index[e.from_msg_id])].append(e)

    threads: list[ParallelThread] = []
    uncertain: list[str] = []

    ordered_comps = sorted(
        comps.items(),
        key=lambda kv: (-len(kv[1]), messages[kv[1][0]].ts_ms, str(messages[kv[1][0]].msg_id)),
    )
    t_seq = 0
    for root_i, idxs in ordered_comps:
        idxs_sorted = sorted(idxs)
        if len(idxs_sorted) < 2:
            uncertain.append(str(messages[idxs_sorted[0]].msg_id))
            continue
        t_seq += 1
        c_edges = edge_by_comp[root_i]
        hard_cnt = sum(1 for e in c_edges if e.edge_kind == "hard_reply")
        soft_cnt = sum(1 for e in c_edges if e.edge_kind == "soft_relay")
        tf_comp: Counter[str] = Counter()
        for i in idxs_sorted:
            tf_comp.update(tokens_per_msg[i])
        top_terms = tuple(t for t, _ in tf_comp.most_common(6))
        participants = tuple(sorted({str(messages[i].member_key) for i in idxs_sorted}))
        max_d = max((_hard_depth(i, set()) for i in idxs_sorted), default=0)
        threads.append(
            ParallelThread(
                thread_id=f"thr_{t_seq}",
                root_msg_id=str(messages[idxs_sorted[0]].msg_id),
                msg_ids=tuple(str(messages[i].msg_id) for i in idxs_sorted),
                participants=participants,
                top_terms=top_terms,
                start_ts_ms=messages[idxs_sorted[0]].ts_ms,
                end_ts_ms=messages[idxs_sorted[-1]].ts_ms,
                hard_edge_count=hard_cnt,
                soft_edge_count=soft_cnt,
                max_reply_depth=max_d,
            )
        )

    return TopicRelayResult(
        edges=edges,
        threads=threads,
        uncertain_msg_ids=uncertain,
        max_hard_reply_depth=max_hard_depth,
    )
