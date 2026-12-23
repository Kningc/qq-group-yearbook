"""L2 word domain metrics: word cloud, density, collocations, kaomoji, punct style, habit.

Also re-exports `topic_trends` metrics so importing `word_topic` registers both `word` & `topic`.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

from app.domain.enums import AvailabilityStatus, EvidenceTier, MetricClass, MetricLayer
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.domains.topic_trends import compute_topic_qa_links, compute_topic_trends
from app.measure.domains.word_topic_helpers import (
    compute_punct_vector,
    cosine_similarity,
    extract_abbrevs,
    extract_kaomojis,
    is_punct_only,
)
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric
from app.nlp.fingerprint import compute_personal_fingerprints

__all__ = [
    "compute_topic_qa_links",
    "compute_topic_trends",
    "compute_word_habit",
    "compute_word_overview",
]

_ALG_VER = "2.4.0"
_HABIT_ALG_VER = "2.5.0"
_HABIT_GATE_REASON = "不满足个人词汇指纹最低样本门槛（需全群发言人 >= 3 且成员有效文本 >= 30）"


@register_metric(
    metric_id="word.overview",
    domain="word",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_lexicon=True,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
    algorithm_version=_ALG_VER,
)
def compute_word_overview(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Word cloud, density, repeats, abbreviations, collocations, kaomoji, punctuation."""
    valid = ctx.valid_messages()
    tokens_per_msg = ctx.analyzed_tokens()
    analyzable_total = sum(1 for m in valid if m.has_analyzable_text)
    if analyzable_total == 0:
        return MetricResult(
            metric_id="word.overview",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效可分析文本消息",
        )

    term_tf: Counter[str] = Counter()
    term_df: Counter[str] = Counter()
    term_users: dict[str, set[str]] = defaultdict(set)
    term_first_ts: dict[str, int] = {}
    term_sample_msg: dict[str, str] = {}

    bigram_tf: Counter[tuple[str, str]] = Counter()
    bigram_users: dict[tuple[str, str], set[str]] = defaultdict(set)
    bigram_first_ts: dict[tuple[str, str], int] = {}

    repeat_in_msg_count = 0
    repeat_in_msg_terms: Counter[str] = Counter()
    punct_only_count = 0
    abbrev_tf: Counter[str] = Counter()
    abbrev_users: dict[str, set[str]] = defaultdict(set)
    abbrev_first_ts: dict[str, int] = {}
    kaomoji_tf: Counter[str] = Counter()
    kaomoji_first_ts: dict[str, int] = {}

    group_punct: Counter[str] = Counter()
    member_punct: dict[str, Counter[str]] = defaultdict(Counter)
    member_chars: Counter[str] = Counter()
    total_chars = 0
    total_tokens = 0

    for msg, toks in zip(valid, tokens_per_msg, strict=True):
        if not msg.has_analyzable_text:
            continue
        mk = str(msg.member_key)
        total_chars += msg.char_count
        member_chars[mk] += msg.char_count

        if is_punct_only(msg.clean_text):
            punct_only_count += 1

        pv = compute_punct_vector(msg.clean_text)
        group_punct.update(pv)
        member_punct[mk].update(pv)

        for ab in set(extract_abbrevs(msg.clean_text)):
            abbrev_tf[ab] += 1
            abbrev_users[ab].add(mk)
            if ab not in abbrev_first_ts:
                abbrev_first_ts[ab] = msg.ts_ms

        for km in extract_kaomojis(msg.clean_text):
            kaomoji_tf[km] += 1
            if km not in kaomoji_first_ts:
                kaomoji_first_ts[km] = msg.ts_ms

        if not toks:
            continue
        total_tokens += len(toks)
        local_counts = Counter(toks)
        has_repeat = False
        for term, cnt in local_counts.items():
            term_tf[term] += cnt
            term_df[term] += 1
            term_users[term].add(mk)
            if term not in term_first_ts:
                term_first_ts[term] = msg.ts_ms
                term_sample_msg[term] = str(msg.msg_id)
            if cnt >= 2:
                has_repeat = True
                repeat_in_msg_terms[term] += 1
        if has_repeat:
            repeat_in_msg_count += 1

        for i in range(len(toks) - 1):
            a, b = toks[i], toks[i + 1]
            if a == b:
                continue
            pair = (a, b)
            bigram_tf[pair] += 1
            bigram_users[pair].add(mk)
            if pair not in bigram_first_ts:
                bigram_first_ts[pair] = msg.ts_ms

    ranked_cloud = rank_candidates(
        [
            RankCandidate(
                canonical_key=t,
                primary_value=float(df),
                first_ts_ms=term_first_ts[t],
                payload={
                    "term": t,
                    "doc_freq": df,
                    "tf": term_tf[t],
                    "mention_rate": round((df / analyzable_total) * 1000.0, 2),
                    "unique_users": len(term_users[t]),
                    "sample_msg_id": term_sample_msg[t],
                },
            )
            for t, df in term_df.items()
        ],
        top_n=80,
    )

    pair_candidates: list[RankCandidate[dict[str, Any]]] = []
    denom_tok = max(1, total_tokens)
    for (a, b), cnt in bigram_tf.items():
        if cnt < 3 or len(bigram_users[(a, b)]) < 2:
            continue
        pmi = math.log2((cnt / denom_tok) / ((term_tf[a] / denom_tok) * (term_tf[b] / denom_tok)))
        if pmi <= 0.5:
            continue
        pair_candidates.append(
            RankCandidate(
                canonical_key=f"{a}+{b}",
                primary_value=float(cnt),
                first_ts_ms=bigram_first_ts[(a, b)],
                payload={
                    "left": a,
                    "right": b,
                    "count": cnt,
                    "unique_users": len(bigram_users[(a, b)]),
                    "pmi": round(pmi, 3),
                },
            )
        )
    ranked_pairs = rank_candidates(pair_candidates, top_n=20)

    ranked_abbrev = rank_candidates(
        [
            RankCandidate(
                canonical_key=ab,
                primary_value=float(cnt),
                first_ts_ms=abbrev_first_ts[ab],
                payload={"abbrev": ab, "count": cnt, "unique_users": len(abbrev_users[ab])},
            )
            for ab, cnt in abbrev_tf.items()
            if cnt >= 2 and len(abbrev_users[ab]) >= 2
        ],
        top_n=20,
    )

    ranked_kaomoji = rank_candidates(
        [
            RankCandidate(
                canonical_key=km,
                primary_value=float(cnt),
                first_ts_ms=kaomoji_first_ts[km],
                payload={"kaomoji": km, "count": cnt},
            )
            for km, cnt in kaomoji_tf.items()
            if cnt >= 2
        ],
        top_n=15,
    )

    punct_keys = ("question", "exclaim", "ellipsis", "tilde", "comma_period", "brackets")
    group_punct_per_1k = {
        k: round((group_punct[k] / max(1, total_chars)) * 1000.0, 2) for k in punct_keys
    }
    member_styles: list[dict[str, Any]] = []
    vecs: dict[str, list[float]] = {}
    for mk, ch in sorted(member_chars.items()):
        if ch < 200:
            continue
        per_1k = {k: round((member_punct[mk][k] / ch) * 1000.0, 2) for k in punct_keys}
        vecs[mk] = [per_1k[k] for k in punct_keys]
        member_styles.append({"member_key": mk, "chars": ch, "per_1k_chars": per_1k})

    similar_punct_pairs: list[dict[str, Any]] = []
    style_mks = sorted(vecs.keys())
    if len(style_mks) >= 3:
        for i, m1 in enumerate(style_mks):
            for m2 in style_mks[i + 1 :]:
                sim = cosine_similarity(vecs[m1], vecs[m2])
                if sim > 0.0:
                    similar_punct_pairs.append(
                        {"member_a": m1, "member_b": m2, "similarity": round(sim, 4)}
                    )
        similar_punct_pairs.sort(
            key=lambda r: (-float(r["similarity"]), str(r["member_a"]), str(r["member_b"]))
        )

    return MetricResult(
        metric_id="word.overview",
        availability=AvailabilityStatus.OK,
        data={
            "density": {
                "analyzable_text_count": analyzable_total,
                "total_tokens": total_tokens,
                "unique_tokens": len(term_tf),
                "avg_tokens_per_text": round(total_tokens / analyzable_total, 2),
                "lexical_diversity": round(len(term_tf) / max(1, total_tokens), 4),
            },
            "repeat_in_msg": {
                "message_count": repeat_in_msg_count,
                "share": round(repeat_in_msg_count / analyzable_total, 4),
                "top_terms": [
                    {"term": t, "message_count": c} for t, c in repeat_in_msg_terms.most_common(15)
                ],
            },
            "punct_only": {
                "message_count": punct_only_count,
                "share": round(punct_only_count / analyzable_total, 4),
            },
            "cloud": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_cloud.items
            ],
            "abbrev": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_abbrev.items
            ],
            "pairs": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_pairs.items
            ],
            "kaomoji": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_kaomoji.items
            ],
            "punct_persona": {
                "group_per_1k_chars": group_punct_per_1k,
                "eligible_member_count": len(member_styles),
                "members": member_styles[:30],
                "similar_pairs": similar_punct_pairs[:10],
            },
        },
        denominators={
            "analyzable_text_message_count": analyzable_total,
            "total_tokens": total_tokens,
        },
    )


@register_metric(
    metric_id="word.habit",
    domain="word",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_lexicon=True,
    min_sample=30,
    evidence_tier=EvidenceTier.ALGORITHMIC_INFERENCE,
    supports_personal=True,
    algorithm_version=_HABIT_ALG_VER,
)
def compute_word_habit(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Personal lexical fingerprints via Monroe Log-Odds with Informative Dirichlet Prior."""
    valid = ctx.valid_messages()
    tokens_per_msg = ctx.analyzed_tokens()

    member_msgs: dict[str, list[list[str]]] = defaultdict(list)
    first_ts_by_member: dict[str, dict[str, int]] = defaultdict(dict)
    for msg, toks in zip(valid, tokens_per_msg, strict=True):
        if not msg.has_analyzable_text:
            continue
        mk = str(msg.member_key)
        member_msgs[mk].append(toks)
        fmap = first_ts_by_member[mk]
        for t in toks:
            if t not in fmap:
                fmap[t] = msg.ts_ms

    group_ok, fps = compute_personal_fingerprints(member_msgs, first_ts_by_member, top_n=20)
    eligible_cnt = sum(1 for fp in fps if fp.eligible)
    if not group_ok or eligible_cnt == 0:
        return MetricResult(
            metric_id="word.habit",
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            data={
                "algorithm": "log_odds_informative_dirichlet_prior",
                "alpha_0": 200.0,
                "min_speakers": 3,
                "min_member_texts": 30,
                "eligible_member_count": eligible_cnt,
                "members": [
                    {
                        "member_key": fp.member_key,
                        "analyzable_text_count": fp.analyzable_text_count,
                        "eligible": fp.eligible,
                        "reason": fp.reason,
                        "terms": [],
                    }
                    for fp in fps
                ],
            },
            diagnostic_reason=_HABIT_GATE_REASON,
        )

    return MetricResult(
        metric_id="word.habit",
        availability=AvailabilityStatus.OK,
        data={
            "algorithm": "log_odds_informative_dirichlet_prior",
            "alpha_0": 200.0,
            "min_speakers": 3,
            "min_member_texts": 30,
            "eligible_member_count": eligible_cnt,
            "members": [
                {
                    "member_key": fp.member_key,
                    "analyzable_text_count": fp.analyzable_text_count,
                    "total_tokens": fp.total_tokens,
                    "eligible": fp.eligible,
                    "reason": fp.reason,
                    "terms": [
                        {
                            "term": t.term,
                            "z_score": t.z_score,
                            "log_odds": t.log_odds,
                            "member_tf": t.member_tf,
                            "group_tf": t.group_tf,
                            "member_rate_per_1k": t.member_rate_per_1k,
                            "group_rate_per_1k": t.group_rate_per_1k,
                        }
                        for t in fp.terms
                    ],
                }
                for fp in fps
            ],
        },
        denominators={"speaker_count": len(fps), "eligible_member_count": eligible_cnt},
    )
