"""L2 de-psychometric behavior 4-letter card, behavioral twins, & cross crowd metrics."""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from datetime import date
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
_LEXICON_ALG_VER = "2.4.0"  # for the two metrics that count words
CARD_MIN_SPEAKERS = 5
CARD_MIN_MEMBER_MSGS = 30
TWIN_MIN_MEMBER_MSGS = 15

_CARD_DISCLAIMER = (
    "群聊行为四字母卡仅依据当前数据集内达标成员的相对中位数分位生成（E/I 活跃密度、"
    "N/S 话题广度、F/T 互动倾向、J/P 出勤与作息规律），属于趣味互动偏好标签，绝非心理人格测评。"
)


def _hour_regularity(hours: list[int]) -> float:
    tot = sum(hours)
    if tot <= 0:
        return 0.0
    ent = 0.0
    for c in hours:
        if c > 0:
            p = c / tot
            ent -= p * math.log2(p)
    max_ent = math.log2(24.0)
    return max(0.0, min(1.0, 1.0 - (ent / max_ent)))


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
    metric_id="play.behavior_card",
    domain="play",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_bot_roster=True,
    depends_on_lexicon=True,
    min_sample=30,
    evidence_tier=EvidenceTier.ALGORITHMIC_INFERENCE,
    supports_personal=True,
    algorithm_version=_LEXICON_ALG_VER,
)
def compute_play_behavior_card(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """De-psychometric 4-letter group chat behavior card with explicit thresholds & tie flags."""
    valid = ctx.valid_messages()
    time_parts = ctx.valid_time_parts()
    tokens_per_msg = ctx.analyzed_tokens()
    if not valid:
        return MetricResult(
            metric_id="play.behavior_card",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    confirmed_bots = {str(m.member_key) for m in ctx.members() if m.is_bot_confirmed}
    group_days: set[date] = set()
    msg_cnt: Counter[str] = Counter()
    member_days: dict[str, set[date]] = defaultdict(set)
    member_hours: dict[str, list[int]] = defaultdict(lambda: [0] * 24)
    member_unique_toks: dict[str, set[str]] = defaultdict(set)
    member_total_toks: Counter[str] = Counter()

    for m, (m_date, _wd, hr, _ym), toks in zip(valid, time_parts, tokens_per_msg, strict=True):
        mk = str(m.member_key)
        if mk in confirmed_bots:
            continue
        group_days.add(m_date)
        msg_cnt[mk] += 1
        member_days[mk].add(m_date)
        member_hours[mk][hr] += 1
        if toks:
            member_total_toks[mk] += len(toks)
            member_unique_toks[mk].update(toks)

    total_speakers = len(msg_cnt)
    edges = ctx.interactions()
    ix_cnt: Counter[str] = Counter()
    for e in edges:
        ix_cnt[str(e.from_member)] += 1
        ix_cnt[str(e.to_member)] += 1

    group_active_days = max(1, len(group_days))
    eligible_mks = sorted(mk for mk, c in msg_cnt.items() if c >= CARD_MIN_MEMBER_MSGS)

    if total_speakers < CARD_MIN_SPEAKERS or len(eligible_mks) == 0:
        return MetricResult(
            metric_id="play.behavior_card",
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            data={
                "disclaimer": _CARD_DISCLAIMER,
                "min_speakers": CARD_MIN_SPEAKERS,
                "min_member_msgs": CARD_MIN_MEMBER_MSGS,
                "eligible_member_count": len(eligible_mks),
                "thresholds": None,
                "cards": [],
            },
            diagnostic_reason=(
                f"发言成员 {total_speakers} 人、达标成员 {len(eligible_mks)} 人，低于门槛"
                f"（需全群发言人 ≥{CARD_MIN_SPEAKERS} 且至少 1 人有效发言"
                f" ≥{CARD_MIN_MEMBER_MSGS} 条）"
            ),
        )

    raw_axes: dict[str, dict[str, float]] = {}
    for mk in eligible_mks:
        cnt = msg_cnt[mk]
        act_d = max(1, len(member_days[mk]))
        ei = cnt / act_d
        tot_t = max(1, member_total_toks[mk])
        ns = len(member_unique_toks[mk]) / math.sqrt(tot_t)
        ft = ix_cnt[mk] / cnt
        jp = 0.5 * (act_d / group_active_days) + 0.5 * _hour_regularity(member_hours[mk])
        raw_axes[mk] = {"ei": ei, "ns": ns, "ft": ft, "jp": jp}

    med_ei = float(statistics.median(v["ei"] for v in raw_axes.values()))
    med_ns = float(statistics.median(v["ns"] for v in raw_axes.values()))
    med_ft = float(statistics.median(v["ft"] for v in raw_axes.values()))
    med_jp = float(statistics.median(v["jp"] for v in raw_axes.values()))

    def _assign(val: float, med: float, left: str, right: str) -> tuple[str, bool]:
        is_tie = abs(val - med) <= 1e-9
        return (left if val >= med - 1e-9 else right), is_tie

    cards: list[dict[str, Any]] = []
    for mk in eligible_mks:
        ax = raw_axes[mk]
        l_ei, t_ei = _assign(ax["ei"], med_ei, "E", "I")
        l_ns, t_ns = _assign(ax["ns"], med_ns, "N", "S")
        l_ft, t_ft = _assign(ax["ft"], med_ft, "F", "T")
        l_jp, t_jp = _assign(ax["jp"], med_jp, "J", "P")
        code = f"{l_ei}{l_ns}{l_ft}{l_jp}"
        cards.append(
            {
                "member_key": mk,
                "code": code,
                "valid_message_count": msg_cnt[mk],
                "has_boundary_tie": any((t_ei, t_ns, t_ft, t_jp)),
                "axes": {
                    "EI": {
                        "letter": l_ei,
                        "value": round(ax["ei"], 3),
                        "median": round(med_ei, 3),
                        "is_boundary_tie": t_ei,
                        "formula": "valid_message_count / active_days",
                    },
                    "NS": {
                        "letter": l_ns,
                        "value": round(ax["ns"], 3),
                        "median": round(med_ns, 3),
                        "is_boundary_tie": t_ns,
                        "formula": "unique_tokens / sqrt(total_tokens)",
                    },
                    "FT": {
                        "letter": l_ft,
                        "value": round(ax["ft"], 3),
                        "median": round(med_ft, 3),
                        "is_boundary_tie": t_ft,
                        "formula": "(interactions_sent + interactions_recv) / valid_message_count",
                    },
                    "JP": {
                        "letter": l_jp,
                        "value": round(ax["jp"], 3),
                        "median": round(med_jp, 3),
                        "is_boundary_tie": t_jp,
                        "formula": "0.5*(active/group_days)+0.5*(1-H_hour/log2(24))",
                    },
                },
            }
        )

    return MetricResult(
        metric_id="play.behavior_card",
        availability=AvailabilityStatus.OK,
        data={
            "disclaimer": _CARD_DISCLAIMER,
            "min_speakers": CARD_MIN_SPEAKERS,
            "min_member_msgs": CARD_MIN_MEMBER_MSGS,
            "eligible_member_count": len(cards),
            "thresholds": {
                "EI_median": round(med_ei, 3),
                "NS_median": round(med_ns, 3),
                "FT_median": round(med_ft, 3),
                "JP_median": round(med_jp, 3),
            },
            "cards": cards,
        },
        denominators={"speaker_count": total_speakers, "eligible_member_count": len(cards)},
    )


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
