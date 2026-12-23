"""L2 behavioral twins and cross crowd metrics."""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from typing import Any

from app.domain.enums import (
    AvailabilityStatus,
    ElementType,
    EvidenceTier,
    MetricClass,
    MetricLayer,
)
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.registry import register_metric

_ALG_VER = "2.3.0"
_LEXICON_ALG_VER = "2.6.0"  # for the metric that counts words
TWIN_MIN_MEMBER_MSGS = 15


def _cosine_counter(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    dot = sum(cnt * big[k] for k, cnt in small.items() if k in big)
    return dot / (na * nb)


def _cosine_vec(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


@register_metric(
    metric_id="person.twin",
    domain="person",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    depends_on_lexicon=True,
    min_sample=15,
    evidence_tier=EvidenceTier.ALGORITHMIC_INFERENCE,
    algorithm_version=_LEXICON_ALG_VER,
)
def compute_person_twin(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Find behaviorally similar member pairs across rhythm, length, vocabulary, media, & social."""
    valid = ctx.valid_messages()
    time_parts = ctx.valid_time_parts()
    tokens_per_msg = ctx.analyzed_tokens()
    confirmed_bots = {str(m.member_key) for m in ctx.members() if m.is_bot_confirmed}

    msg_cnt: Counter[str] = Counter()
    char_sum: Counter[str] = Counter()
    media_cnt: Counter[str] = Counter()
    hours: dict[str, list[float]] = defaultdict(lambda: [0.0] * 24)
    vocab: dict[str, Counter[str]] = defaultdict(Counter)

    for m, (_d, _wd, hr, _ym), toks in zip(valid, time_parts, tokens_per_msg, strict=True):
        mk = str(m.member_key)
        if mk in confirmed_bots:
            continue
        msg_cnt[mk] += 1
        char_sum[mk] += m.char_count
        hours[mk][hr] += 1.0
        if any(e.elem_type == ElementType.IMAGE for e in m.elements):
            media_cnt[mk] += 1
        if toks:
            vocab[mk].update(toks)

    ix_cnt: Counter[str] = Counter()
    for e in ctx.interactions():
        ix_cnt[str(e.from_member)] += 1
        ix_cnt[str(e.to_member)] += 1

    eligible = sorted(mk for mk, c in msg_cnt.items() if c >= TWIN_MIN_MEMBER_MSGS)
    if len(eligible) < 2:
        return MetricResult(
            metric_id="person.twin",
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            data={"pairs": [], "eligible_member_count": len(eligible)},
            diagnostic_reason=(
                f"发言 ≥{TWIN_MIN_MEMBER_MSGS} 条成员不足 2 人，无法匹配行为相似成员"
            ),
        )

    pairs: list[dict[str, Any]] = []
    for i, m1 in enumerate(eligible):
        for m2 in eligible[i + 1 :]:
            s_rhythm = _cosine_vec(hours[m1], hours[m2])
            s_vocab = _cosine_counter(vocab[m1], vocab[m2])
            l1, l2 = char_sum[m1] / msg_cnt[m1], char_sum[m2] / msg_cnt[m2]
            s_len = 1.0 - min(1.0, abs(l1 - l2) / max(10.0, l1, l2))
            mr1, mr2 = media_cnt[m1] / msg_cnt[m1], media_cnt[m2] / msg_cnt[m2]
            s_media = 1.0 - min(1.0, abs(mr1 - mr2))
            ir1, ir2 = ix_cnt[m1] / msg_cnt[m1], ix_cnt[m2] / msg_cnt[m2]
            s_ix = 1.0 - min(1.0, abs(ir1 - ir2) / max(0.5, ir1, ir2))

            overall = 0.25 * s_rhythm + 0.25 * s_vocab + 0.20 * s_len + 0.15 * s_media + 0.15 * s_ix
            pairs.append(
                {
                    "member_a": m1,
                    "member_b": m2,
                    "similarity": round(overall, 4),
                    "sample_a": msg_cnt[m1],
                    "sample_b": msg_cnt[m2],
                    "dimensions": {
                        "rhythm": round(s_rhythm, 3),
                        "vocab": round(s_vocab, 3),
                        "length": round(s_len, 3),
                        "media": round(s_media, 3),
                        "interaction": round(s_ix, 3),
                    },
                }
            )

    pairs.sort(key=lambda p: (-float(p["similarity"]), str(p["member_a"]), str(p["member_b"])))
    return MetricResult(
        metric_id="person.twin",
        availability=AvailabilityStatus.OK,
        data={"eligible_member_count": len(eligible), "pairs": pairs[:15]},
        denominators={"eligible_member_count": len(eligible)},
    )


@register_metric(
    metric_id="cross.crowds",
    domain="cross",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    min_sample=3,
    evidence_tier=EvidenceTier.RECORDED_FACT,
    algorithm_version=_ALG_VER,
)
def compute_cross_crowds(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Link/card sharing habits and message length, each compared with message volume."""
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="cross.crowds",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    msg_cnt: Counter[str] = Counter()
    share_cnt: Counter[str] = Counter()
    char_sum: Counter[str] = Counter()

    for m in valid:
        mk = str(m.member_key)
        msg_cnt[mk] += 1
        char_sum[mk] += m.char_count
        if m.urls or any(e.elem_type == ElementType.JSON for e in m.elements):
            share_cnt[mk] += 1

    if len(msg_cnt) < 3:
        return MetricResult(
            metric_id="cross.crowds",
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            diagnostic_reason="发言成员不足 3 人",
        )

    med_vol = float(statistics.median(msg_cnt.values()))
    card_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    len_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for mk, cnt in sorted(msg_cnt.items()):
        vol_tag = "高频发言" if cnt >= med_vol else "低频发言"
        share_rate = share_cnt[mk] / cnt
        share_tag = "爱分享" if share_rate >= 0.05 else "少分享"
        card_buckets[f"{vol_tag}·{share_tag}"].append(
            {"member_key": mk, "messages": cnt, "shares": share_cnt[mk]}
        )

        avg_len = char_sum[mk] / cnt
        len_tag = "长文派(≥20字)" if avg_len >= 20.0 else "短句派(<20字)"
        len_buckets[f"{vol_tag}·{len_tag}"].append(
            {"member_key": mk, "messages": cnt, "avg_chars": round(avg_len, 1)}
        )

    return MetricResult(
        metric_id="cross.crowds",
        availability=AvailabilityStatus.OK,
        data={
            "volume_median": round(med_vol, 1),
            "card_crowd": [
                {"group": k, "member_count": len(v), "members": v}
                for k, v in sorted(card_buckets.items())
            ],
            "length_crowd": [
                {"group": k, "member_count": len(v), "members": v}
                for k, v in sorted(len_buckets.items())
            ],
        },
        denominators={"speaker_count": len(msg_cnt)},
    )
