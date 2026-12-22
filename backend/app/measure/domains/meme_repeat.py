"""L2 meme & repeat-chain metrics implementing ADR-001 §2.5.

Strictly separates multi-person repeat chains (`total_count >= 3` and `unique_users >= 2`,
gap <= 10 min, max_interjections <= 2) from single-user spam (`unique_users == 1`).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

import regex

from app.domain.enums import AvailabilityStatus, EvidenceTier, MetricClass, MetricLayer
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric
from app.nlp.lexicon_rules import strip_urls
from app.nlp.tokenizer import normalize_for_search

_ALG_VER = "2.4.1"
REPEAT_MAX_GAP_MS = 600_000  # 10 minutes
REPEAT_MAX_INTERJECTIONS = 2
REPEAT_MIN_COUNT = 3
REPEAT_MIN_USERS = 2
NUMERIC_MIN_BARE_RATE = 0.2  # below this a number is mostly a quantity inside a sentence

_WS_COLLAPSE_RE = regex.compile(r"\s+")
_PURE_PUNCT_RE = regex.compile(r"^[\p{P}\p{S}\s]+$")
_NUM_RUN_RE = regex.compile(r"(?<![a-z0-9])[0-9]{2,15}(?![a-z0-9])")
_CIRCLED_NUM_RE = regex.compile(r"[①②③④⑤⑥⑦⑧⑨⑩⓪]{2,8}")
_PHONE_RE = regex.compile(r"^1[3-9]\d{9}$")
_KNOWN_LONG_MEME_NUMS: frozenset[str] = frozenset({"114514", "1919810", "1145141919810"})
_TRAILING_REPEAT_RE = regex.compile(r"(.)\1{2,}$")


def _norm_utterance(text: str) -> str:
    cleaned = strip_urls(text)
    collapsed = _WS_COLLAPSE_RE.sub(" ", cleaned).strip()
    return normalize_for_search(collapsed)


def _canonical_variant_key(norm_text: str) -> str:
    """Group trivial repeated-character stretches (e.g. 6666 -> 666, 哈哈哈哈 -> 哈哈哈)."""
    return str(_TRAILING_REPEAT_RE.sub(lambda m: str(m.group(1)) * 3, norm_text))


def _classify_numeric_filter_reason(raw_text: str, start: int, end: int, num: str) -> str | None:
    """Return filter reason string if candidate number should be excluded, else None."""
    if _PHONE_RE.match(num):
        return "phone_number"
    if len(num) >= 7 and num not in _KNOWN_LONG_MEME_NUMS:
        return "long_id_or_account"

    left = raw_text[max(0, start - 3) : start]
    right = raw_text[end : min(len(raw_text), end + 4)].lower()

    # Decimals / versions
    if left.endswith(".") or right.startswith("."):
        return "decimal_or_version"
    # Clock times HH:MM
    if left.endswith(":") or right.startswith(":") or left.endswith("：") or right.startswith("："):
        return "clock_time"
    # Dates / years
    if (
        right.startswith(("年", "月", "日", "号", "-", "/"))
        or left.endswith(("年", "月", "-", "/"))
        or (len(num) == 4 and 1900 <= int(num) <= 2099 and (right[:1] in {"年", "-", "/"}))
    ):
        return "date_or_year"
    # Currency / percentages / units
    if right.startswith(("%", "％", "元", "块", "折", "px", "ms", "mb", "gb", "kb", "kg")):
        return "measurement_or_price"
    if left.endswith(("¥", "$", "￥")):
        return "measurement_or_price"
    return None


@register_metric(
    metric_id="meme.overview",
    domain="meme",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_lexicon=True,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
    algorithm_version=_ALG_VER,
)
def compute_meme_overview(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Short memes, multi-person repeat chains (vs single-user spam), numeric memes & stats."""
    valid = ctx.valid_messages()
    time_parts = ctx.valid_time_parts()
    if not valid:
        return MetricResult(
            metric_id="meme.overview",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    # 1. Repeat chains (active sliding chains with gap <= 10min, interjections <= 2)
    # State per active utterance text: dict tracking hits and interjections since last hit.
    active_chains: dict[str, dict[str, Any]] = {}
    closed_chains: list[dict[str, Any]] = []

    # 2. Short memes & numeric memes accumulators
    short_hits: dict[str, list[tuple[int, str, str, str]]] = defaultdict(list)
    short_total_candidates = 0
    short_filtered: Counter[str] = Counter()

    numeric_hits: dict[str, list[tuple[int, str, str, str, bool]]] = defaultdict(list)
    numeric_total_candidates = 0
    numeric_filtered: Counter[str] = Counter()

    for msg, (m_date, _wd, _hr, _ym) in zip(valid, time_parts, strict=True):
        day_str = m_date.isoformat()
        mk = str(msg.member_key)
        mid = str(msg.msg_id)
        norm = _norm_utterance(msg.clean_text) if msg.has_analyzable_text else ""

        # Advance / flush active repeat chains
        to_close: list[str] = []
        for utt, st in active_chains.items():
            if utt == norm and (msg.ts_ms - int(st["last_ts_ms"])) <= REPEAT_MAX_GAP_MS:
                continue
            st["interjections"] += 1
            if (
                st["interjections"] > REPEAT_MAX_INTERJECTIONS
                or (msg.ts_ms - int(st["last_ts_ms"])) > REPEAT_MAX_GAP_MS
            ):
                to_close.append(utt)
        for utt in to_close:
            closed_chains.append(active_chains.pop(utt))

        if norm and not _PURE_PUNCT_RE.match(norm):
            if norm in active_chains:
                st = active_chains[norm]
                st["last_ts_ms"] = msg.ts_ms
                st["interjections"] = 0
                st["hits"].append((msg.ts_ms, mk, mid))
            else:
                active_chains[norm] = {
                    "text": norm,
                    "start_ts_ms": msg.ts_ms,
                    "last_ts_ms": msg.ts_ms,
                    "interjections": 0,
                    "hits": [(msg.ts_ms, mk, mid)],
                }

        if not msg.has_analyzable_text:
            continue

        # Short meme candidate extraction (1..12 chars, non-numeric, non-single-punct)
        if norm:
            short_total_candidates += 1
            if len(norm) > 12:
                short_filtered["too_long"] += 1
            elif _PURE_PUNCT_RE.match(norm):
                short_filtered["pure_punct"] += 1
            elif norm.isdigit():
                short_filtered["pure_numeric"] += 1
            else:
                short_hits[norm].append((msg.ts_ms, mk, day_str, mid))

        # Numeric meme candidate extraction
        raw_no_url = strip_urls(msg.clean_text)
        seen_num_in_msg: set[str] = set()
        for m_num in _NUM_RUN_RE.finditer(raw_no_url):
            num_str = m_num.group(0)
            numeric_total_candidates += 1
            reason = _classify_numeric_filter_reason(
                raw_no_url, m_num.start(), m_num.end(), num_str
            )
            if reason is not None:
                numeric_filtered[reason] += 1
                continue
            if num_str not in seen_num_in_msg:
                seen_num_in_msg.add(num_str)
                is_bare = raw_no_url.strip() == num_str
                numeric_hits[num_str].append((msg.ts_ms, mk, day_str, mid, is_bare))

        for m_circ in _CIRCLED_NUM_RE.finditer(raw_no_url):
            circ_str = m_circ.group(0)
            numeric_total_candidates += 1
            if circ_str not in seen_num_in_msg:
                seen_num_in_msg.add(circ_str)
                is_bare = raw_no_url.strip() == circ_str
                numeric_hits[circ_str].append((msg.ts_ms, mk, day_str, mid, is_bare))

    closed_chains.extend(active_chains.values())

    # Separate multi-person repeat chains vs single-user spam!
    multi_chains: list[dict[str, Any]] = []
    single_user_spam: list[dict[str, Any]] = []
    initiator_counts: Counter[str] = Counter()
    initiator_first_ts: dict[str, int] = {}
    first_follower_counts: Counter[str] = Counter()
    first_follower_first_ts: dict[str, int] = {}
    follower_total_counts: Counter[str] = Counter()
    follower_first_ts: dict[str, int] = {}
    repeat_text_chains: Counter[str] = Counter()

    for ch in closed_chains:
        hits: list[tuple[int, str, str]] = ch["hits"]
        if len(hits) < REPEAT_MIN_COUNT:
            continue
        users_ordered = [h[1] for h in hits]
        uniq_users = set(users_ordered)
        if len(uniq_users) < REPEAT_MIN_USERS:
            single_user_spam.append(
                {
                    "text": ch["text"],
                    "member_key": hits[0][1],
                    "count": len(hits),
                    "start_ts_ms": hits[0][0],
                    "end_ts_ms": hits[-1][0],
                    "msg_ids": [h[2] for h in hits],
                }
            )
            continue

        init_mk = hits[0][1]
        init_ts = hits[0][0]
        first_dist_mk: str | None = None
        first_dist_ts = init_ts
        for ts, mk, _mid in hits[1:]:
            follower_total_counts[mk] += 1
            if mk not in follower_first_ts:
                follower_first_ts[mk] = ts
            if first_dist_mk is None and mk != init_mk:
                first_dist_mk = mk
                first_dist_ts = ts

        initiator_counts[init_mk] += 1
        if init_mk not in initiator_first_ts:
            initiator_first_ts[init_mk] = init_ts
        if first_dist_mk is not None:
            first_follower_counts[first_dist_mk] += 1
            if first_dist_mk not in first_follower_first_ts:
                first_follower_first_ts[first_dist_mk] = first_dist_ts

        repeat_text_chains[ch["text"]] += 1
        multi_chains.append(
            {
                "text": ch["text"],
                "length": len(hits),
                "unique_users": len(uniq_users),
                "initiator_member_key": init_mk,
                "first_distinct_follower_key": first_dist_mk,
                "participants": sorted(uniq_users),
                "start_ts_ms": hits[0][0],
                "end_ts_ms": hits[-1][0],
                "duration_ms": hits[-1][0] - hits[0][0],
                "anchor_msg_id": hits[0][2],
                "msg_ids": [h[2] for h in hits],
            }
        )

    multi_chains.sort(key=lambda c: (-int(c["length"]), int(c["start_ts_ms"]), str(c["text"])))

    # Short memes with rounds >= 2, tf >= 3, unique_users >= 2, active_days >= 2
    short_cands: list[RankCandidate[dict[str, Any]]] = []
    variant_groups: dict[str, list[str]] = defaultdict(list)
    for utt, rows in short_hits.items():
        if len(rows) < 3:
            short_filtered["below_min_tf"] += 1
            continue
        users = {r[1] for r in rows}
        days = {r[2] for r in rows}
        if len(users) < 2:
            short_filtered["single_user_only"] += 1
            continue
        if len(days) < 2:
            short_filtered["single_day_only"] += 1
            continue
        rounds = 1
        for i in range(1, len(rows)):
            if rows[i][0] - rows[i - 1][0] >= REPEAT_MAX_GAP_MS:
                rounds += 1
        if rounds < 2:
            short_filtered["single_round_only"] += 1
            continue
        vkey = _canonical_variant_key(utt)
        variant_groups[vkey].append(utt)
        short_cands.append(
            RankCandidate(
                canonical_key=utt,
                primary_value=float(len(rows)),
                first_ts_ms=rows[0][0],
                payload={
                    "text": utt,
                    "count": len(rows),
                    "unique_users": len(users),
                    "active_days": len(days),
                    "rounds": rounds,
                    "first_member_key": rows[0][1],
                    "sample_msg_ids": [r[3] for r in rows[:3]],
                },
            )
        )
    ranked_short = rank_candidates(short_cands, top_n=30)

    # Numeric memes: tf >= 3, unique_users >= 2, active_days >= 2, and often sent alone
    num_cands: list[RankCandidate[dict[str, Any]]] = []
    for num, num_rows in numeric_hits.items():
        if len(num_rows) < 3:
            numeric_filtered["below_min_tf"] += 1
            continue
        users = {r[1] for r in num_rows}
        days = {r[2] for r in num_rows}
        if len(users) < 2:
            numeric_filtered["single_user_only"] += 1
            continue
        if len(days) < 2:
            numeric_filtered["single_day_only"] += 1
            continue
        bare_cnt = sum(1 for r in num_rows if r[4])
        # 666 is a meme anywhere; 100 is one only when people send it on its own.
        is_known = (len(num) >= 3 and len(set(num)) == 1) or num in _KNOWN_LONG_MEME_NUMS
        if not is_known and bare_cnt < NUMERIC_MIN_BARE_RATE * len(num_rows):
            numeric_filtered["mostly_inside_sentences"] += 1
            continue
        num_cands.append(
            RankCandidate(
                canonical_key=num,
                primary_value=float(len(num_rows)),
                first_ts_ms=num_rows[0][0],
                payload={
                    "number": num,
                    "count": len(num_rows),
                    "unique_users": len(users),
                    "active_days": len(days),
                    "bare_rate": round(bare_cnt / len(num_rows), 4),
                    "sample_msg_ids": [r[3] for r in num_rows[:3]],
                },
            )
        )
    ranked_numeric = rank_candidates(num_cands, top_n=20)

    ranked_initiators = rank_candidates(
        [
            RankCandidate(
                canonical_key=mk,
                primary_value=float(cnt),
                first_ts_ms=initiator_first_ts[mk],
                payload={"member_key": mk, "initiated_chains": cnt},
            )
            for mk, cnt in initiator_counts.items()
        ],
        top_n=15,
    )
    ranked_followers = rank_candidates(
        [
            RankCandidate(
                canonical_key=mk,
                primary_value=float(cnt),
                first_ts_ms=follower_first_ts[mk],
                payload={
                    "member_key": mk,
                    "follow_messages": cnt,
                    "first_distinct_follow_chains": first_follower_counts.get(mk, 0),
                },
            )
            for mk, cnt in follower_total_counts.items()
        ],
        top_n=15,
    )

    verdicts = [
        {"canonical": vk, "variants": sorted(vs)}
        for vk, vs in sorted(variant_groups.items())
        if len(vs) >= 2
    ][:20]

    return MetricResult(
        metric_id="meme.overview",
        availability=AvailabilityStatus.OK,
        data={
            "hot": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_short.items
            ],
            "repeat": {
                "chain_count": len(multi_chains),
                "longest_chain": multi_chains[0]["length"] if multi_chains else 0,
                "single_user_spam_excluded_count": len(single_user_spam),
                "top_chains": multi_chains[:30],
                "top_repeated_texts": [
                    {"text": t, "chain_count": c} for t, c in repeat_text_chains.most_common(15)
                ],
                "single_user_spam_samples": single_user_spam[:10],
            },
            "numeric": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_numeric.items
            ],
            "verdicts": verdicts,
            "repeat_initiators": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_initiators.items
            ],
            "repeat_followers": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_followers.items
            ],
            "stats": {
                "repeat_window_ms": REPEAT_MAX_GAP_MS,
                "repeat_max_interjections": REPEAT_MAX_INTERJECTIONS,
                "multi_person_chain_count": len(multi_chains),
                "single_user_spam_count": len(single_user_spam),
            },
            "short_stats": {
                "candidate_messages": short_total_candidates,
                "accepted_count": len(short_cands),
                "filtered_reasons": dict(short_filtered),
            },
            "numeric_stats": {
                "candidate_tokens": numeric_total_candidates,
                "accepted_count": len(num_cands),
                "filtered_reasons": dict(numeric_filtered),
            },
        },
        denominators={"valid_message_count": len(valid)},
    )
