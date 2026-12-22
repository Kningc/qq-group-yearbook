"""M2.3 Highlight Candidate Pool scoring engine (ADR-003 §2.4).

Scores candidate burst windows using min-max normalized weighted combination of:
- msg_density (0.25)
- unique_users (0.25)
- reply_depth (0.20)
- max_repeat_chain (0.15)
- sticker_burst (0.15)
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.entities import CanonicalMessage
from app.domain.enums import AvailabilityStatus, ElementType
from app.measure.domains.meme_repeat import (
    _PURE_PUNCT_RE,
    REPEAT_MAX_GAP_MS,
    REPEAT_MAX_INTERJECTIONS,
    REPEAT_MIN_COUNT,
    REPEAT_MIN_USERS,
    _norm_utterance,
)

HIGHLIGHT_WINDOW_MS = 900_000  # 15 minutes
HIGHLIGHT_MIN_MSGS = 8

W_DENSITY = 0.25
W_USERS = 0.25
W_REPLY_DEPTH = 0.20
W_REPEAT_CHAIN = 0.15
W_STICKER_BURST = 0.15


@dataclass(frozen=True)
class HighlightCandidate:
    candidate_id: str
    title: str
    score: float
    start_ts_ms: int
    end_ts_ms: int
    message_count: int
    unique_users: int
    max_reply_depth: int
    max_repeat_chain: int
    sticker_count: int
    trigger_reasons: list[str]
    score_breakdown: dict[str, float]
    anchor_msg_id: str
    sample_msg_ids: list[str]
    participants: list[str]


def _max_reply_depth(msgs: Sequence[CanonicalMessage]) -> int:
    by_id = {str(m.msg_id): m for m in msgs}
    memo: dict[str, int] = {}

    def _depth(mid: str, seen: set[str]) -> int:
        if mid in memo:
            return memo[mid]
        m = by_id.get(mid)
        if m is None or m.reply_to_msg_id is None:
            memo[mid] = 0
            return 0
        ref = str(m.reply_to_msg_id)
        if ref not in by_id or ref in seen:
            memo[mid] = 0
            return 0
        seen.add(mid)
        d = 1 + _depth(ref, seen)
        memo[mid] = d
        return d

    return max((_depth(str(m.msg_id), set()) for m in msgs), default=0)


def _max_multi_repeat_len(msgs: Sequence[CanonicalMessage]) -> int:
    """Exact ADR-001 multi-person repeat chain length (gap <= 10m, interjections <= 2)."""
    active: dict[str, dict[str, Any]] = {}
    closed: list[dict[str, Any]] = []

    for m in msgs:
        mk = str(m.member_key)
        norm = _norm_utterance(m.clean_text) if m.has_analyzable_text else ""

        to_close: list[str] = []
        for utt, st in active.items():
            if utt == norm and (m.ts_ms - int(st["last_ts_ms"])) <= REPEAT_MAX_GAP_MS:
                continue
            st["interjections"] += 1
            if (
                st["interjections"] > REPEAT_MAX_INTERJECTIONS
                or (m.ts_ms - int(st["last_ts_ms"])) > REPEAT_MAX_GAP_MS
            ):
                to_close.append(utt)
        for utt in to_close:
            closed.append(active.pop(utt))

        if norm and not _PURE_PUNCT_RE.match(norm):
            if norm in active:
                active[norm]["last_ts_ms"] = m.ts_ms
                active[norm]["interjections"] = 0
                active[norm]["users"].append(mk)
            else:
                active[norm] = {
                    "last_ts_ms": m.ts_ms,
                    "interjections": 0,
                    "users": [mk],
                }

    closed.extend(active.values())
    best = 0
    for ch in closed:
        users: list[str] = ch["users"]
        if (
            len(users) >= REPEAT_MIN_COUNT
            and len(set(users)) >= REPEAT_MIN_USERS
            and len(users) > best
        ):
            best = len(users)
    return best


def _minmax(values: list[float]) -> list[float]:
    if not values:
        return []
    lo = min(values)
    hi = max(values)
    if hi - lo <= 1e-9:
        return [1.0 if v > 0 else 0.0 for v in values]
    return [(v - lo) / (hi - lo) for v in values]


def build_highlight_candidates(
    valid_messages: Sequence[CanonicalMessage],
    tokens_per_msg: Sequence[Sequence[str]],
    *,
    top_k: int = 20,
) -> tuple[AvailabilityStatus, list[HighlightCandidate], str | None]:
    """Score candidate 15-minute windows and return ranked HighlightCandidates."""
    if len(valid_messages) < HIGHLIGHT_MIN_MSGS:
        return (
            AvailabilityStatus.INSUFFICIENT_SAMPLE,
            [],
            f"有效发言不足 {HIGHLIGHT_MIN_MSGS} 条，无法生成名场面候选池",
        )

    buckets: dict[int, list[int]] = defaultdict(list)
    for idx, m in enumerate(valid_messages):
        buckets[m.ts_ms // HIGHLIGHT_WINDOW_MS].append(idx)

    raw_windows: list[dict[str, Any]] = []
    for ep, idxs in sorted(buckets.items()):
        if len(idxs) < HIGHLIGHT_MIN_MSGS:
            continue
        w_msgs = [valid_messages[i] for i in idxs]
        users = sorted({str(m.member_key) for m in w_msgs})
        if len(users) < 2:
            continue
        span_min = max(1.0, (w_msgs[-1].ts_ms - w_msgs[0].ts_ms) / 60_000.0)
        density = len(w_msgs) / span_min
        reply_depth = _max_reply_depth(w_msgs)
        repeat_len = _max_multi_repeat_len(w_msgs)
        sticker_cnt = sum(
            1
            for m in w_msgs
            for e in m.elements
            if e.elem_type == ElementType.IMAGE and e.sub_type == "sticker"
        )
        tf: Counter[str] = Counter()
        for i in idxs:
            tf.update(tokens_per_msg[i])
        top_words = [t for t, _ in tf.most_common(3)]
        raw_windows.append(
            {
                "ep": ep,
                "msgs": w_msgs,
                "users": users,
                "density": density,
                "reply_depth": reply_depth,
                "repeat_len": repeat_len,
                "sticker_cnt": sticker_cnt,
                "top_words": top_words,
            }
        )

    if not raw_windows:
        return (
            AvailabilityStatus.INSUFFICIENT_SAMPLE,
            [],
            f"暂无单 15 分钟窗口达到 ≥{HIGHLIGHT_MIN_MSGS} 条且 ≥2 人参与的名场面候选",
        )

    n_density = _minmax([float(w["density"]) for w in raw_windows])
    n_users = _minmax([float(len(w["users"])) for w in raw_windows])
    n_reply = _minmax([float(w["reply_depth"]) for w in raw_windows])
    n_repeat = _minmax([float(w["repeat_len"]) for w in raw_windows])
    n_sticker = _minmax([float(w["sticker_cnt"]) for w in raw_windows])

    candidates: list[HighlightCandidate] = []
    for i, w in enumerate(raw_windows):
        score = (
            W_DENSITY * n_density[i]
            + W_USERS * n_users[i]
            + W_REPLY_DEPTH * n_reply[i]
            + W_REPEAT_CHAIN * n_repeat[i]
            + W_STICKER_BURST * n_sticker[i]
        )
        reasons: list[str] = []
        if len(w["msgs"]) >= 15 or n_density[i] >= 0.6:
            reasons.append(f"高频爆发（{len(w['msgs'])} 条）")
        if len(w["users"]) >= 4 or n_users[i] >= 0.6:
            reasons.append(f"多人同频（{len(w['users'])} 人）")
        if int(w["reply_depth"]) >= 2:
            reasons.append(f"深度引用链（深度 {w['reply_depth']}）")
        if int(w["repeat_len"]) >= 3:
            reasons.append(f"多人复读接龙（{w['repeat_len']} 连）")
        if int(w["sticker_cnt"]) >= 3:
            reasons.append(f"表情包轰炸（{w['sticker_cnt']} 张）")
        if not reasons:
            reasons.append(f"讨论密集窗口（{len(w['msgs'])} 条 · {len(w['users'])} 人）")

        cand_msgs: list[CanonicalMessage] = w["msgs"]
        start_ts = cand_msgs[0].ts_ms
        end_ts = cand_msgs[-1].ts_ms
        cand_words: list[str] = w["top_words"]
        title = (
            f"名场面：{' / '.join(cand_words)}"
            if cand_words
            else f"名场面片段（{len(cand_msgs)} 条）"
        )
        candidates.append(
            HighlightCandidate(
                candidate_id=f"hl_{start_ts}_{end_ts}",
                title=title,
                score=round(score * 100.0, 2),
                start_ts_ms=start_ts,
                end_ts_ms=end_ts,
                message_count=len(cand_msgs),
                unique_users=len(w["users"]),
                max_reply_depth=int(w["reply_depth"]),
                max_repeat_chain=int(w["repeat_len"]),
                sticker_count=int(w["sticker_cnt"]),
                trigger_reasons=reasons,
                score_breakdown={
                    "density": round(n_density[i], 4),
                    "unique_users": round(n_users[i], 4),
                    "reply_depth": round(n_reply[i], 4),
                    "repeat_chain": round(n_repeat[i], 4),
                    "sticker_burst": round(n_sticker[i], 4),
                },
                anchor_msg_id=str(cand_msgs[0].msg_id),
                sample_msg_ids=[str(m.msg_id) for m in cand_msgs[:8]],
                participants=list(w["users"]),
            )
        )

    candidates.sort(key=lambda c: (-c.score, c.start_ts_ms, c.candidate_id))
    return AvailabilityStatus.OK, candidates[:top_k], None
