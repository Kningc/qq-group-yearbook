"""M2.1 L2 topic trends, PMI new-word discovery, suspected Q&A, and link classification."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from app.domain.enums import AvailabilityStatus, EvidenceTier, MetricClass, MetricLayer
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.domains.word_topic_helpers import (
    build_period_trends,
    classify_url,
    extract_card_urls,
    is_suspected_question,
)
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric
from app.nlp.newword import NewWordMessageInput, discover_new_words

_ALG_VER = "2.1.0"
_TRENDS_ALG_VER = "2.1.1"
_QA_REPLY_WINDOW_MS = 30 * 60 * 1000  # 30 minutes
_QA_DISCLAIMER = (
    "疑似问句由规则识别，分别报告直接引用、后续有他人发言与推测相关回应，不将接话等同于问题已解决。"
)


def _fill_dates(first_d: date, last_d: date) -> list[str]:
    out: list[str] = []
    cur = first_d
    while cur <= last_d:
        out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _fill_weeks(first_d: date, last_d: date) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    cur = first_d
    while cur <= last_d:
        iso = cur.isocalendar()
        wk = f"{iso.year:04d}-W{iso.week:02d}"
        if wk not in seen:
            seen.add(wk)
            out.append(wk)
        cur += timedelta(days=1)
    return out


def _fill_months(first_d: date, last_d: date) -> list[str]:
    out: list[str] = []
    y, m = first_d.year, first_d.month
    while (y, m) <= (last_d.year, last_d.month):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


@register_metric(
    metric_id="topic.trends",
    domain="topic",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_lexicon=True,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
    algorithm_version=_TRENDS_ALG_VER,
)
def compute_topic_trends(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Daily/weekly/monthly mention rates, rising/cooling/new/comeback, cooccur, lifecycle, PMI."""
    valid = ctx.valid_messages()
    time_parts = ctx.valid_time_parts()
    tokens_per_msg = ctx.analyzed_tokens()

    analyzable_rows = [
        (m, tp, toks)
        for m, tp, toks in zip(valid, time_parts, tokens_per_msg, strict=True)
        if m.has_analyzable_text
    ]
    analyzable_total = len(analyzable_rows)
    if analyzable_total == 0:
        return MetricResult(
            metric_id="topic.trends",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效可分析文本消息",
        )

    day_totals: Counter[str] = Counter()
    week_totals: Counter[str] = Counter()
    month_totals: Counter[str] = Counter()

    day_docs: dict[str, Counter[str]] = defaultdict(Counter)
    day_tf: dict[str, Counter[str]] = defaultdict(Counter)
    day_samples: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))

    week_docs: dict[str, Counter[str]] = defaultdict(Counter)
    week_tf: dict[str, Counter[str]] = defaultdict(Counter)
    week_samples: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))

    month_docs: dict[str, Counter[str]] = defaultdict(Counter)
    month_tf: dict[str, Counter[str]] = defaultdict(Counter)
    month_samples: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))

    global_df: Counter[str] = Counter()
    term_first_ts: dict[str, int] = {}
    cooccur_counts: Counter[tuple[str, str]] = Counter()
    cooccur_users: dict[tuple[str, str], set[str]] = defaultdict(set)
    cooccur_first_ts: dict[tuple[str, str], int] = {}

    newword_inputs: list[NewWordMessageInput] = []

    for msg, (m_date, _wd, _hr, ym), toks in analyzable_rows:
        d_key = m_date.isoformat()
        iso = m_date.isocalendar()
        w_key = f"{iso.year:04d}-W{iso.week:02d}"
        mk = str(msg.member_key)

        day_totals[d_key] += 1
        week_totals[w_key] += 1
        month_totals[ym] += 1
        newword_inputs.append(
            NewWordMessageInput(
                msg_id=str(msg.msg_id),
                member_key=mk,
                day_key=d_key,
                ts_ms=msg.ts_ms,
                clean_text=msg.clean_text,
            )
        )

        if not toks:
            continue
        local_cnt = Counter(toks)
        unique_toks = sorted(local_cnt.keys())
        for term, cnt in local_cnt.items():
            global_df[term] += 1
            if term not in term_first_ts:
                term_first_ts[term] = msg.ts_ms

            for docs_map, tf_map, smp_map, pkey in (
                (day_docs, day_tf, day_samples, d_key),
                (week_docs, week_tf, week_samples, w_key),
                (month_docs, month_tf, month_samples, ym),
            ):
                docs_map[pkey][term] += 1
                tf_map[pkey][term] += cnt
                if len(smp_map[pkey][term]) < 3:
                    smp_map[pkey][term].append(str(msg.msg_id))

        capped = unique_toks[:12]
        for i, t1 in enumerate(capped):
            for t2 in capped[i + 1 :]:
                pair = (t1, t2)
                cooccur_counts[pair] += 1
                cooccur_users[pair].add(mk)
                if pair not in cooccur_first_ts:
                    cooccur_first_ts[pair] = msg.ts_ms

    first_d = analyzable_rows[0][1][0]
    last_d = analyzable_rows[-1][1][0]
    all_days = _fill_dates(first_d, last_d)
    all_weeks = _fill_weeks(first_d, last_d)
    all_months = _fill_months(first_d, last_d)

    top_pool = [t for t, _ in global_df.most_common(80)]
    daily_block = build_period_trends(
        all_days, day_totals, day_docs, day_tf, day_samples, term_first_ts, top_terms_pool=top_pool
    )
    weekly_block = build_period_trends(
        all_weeks,
        week_totals,
        week_docs,
        week_tf,
        week_samples,
        term_first_ts,
        top_terms_pool=top_pool,
    )
    monthly_block = build_period_trends(
        all_months,
        month_totals,
        month_docs,
        month_tf,
        month_samples,
        term_first_ts,
        top_terms_pool=top_pool,
    )

    migration: list[dict[str, Any]] = [
        {
            "month": ym,
            "analyzable_text_count": month_totals.get(ym, 0),
            "top_terms": [
                {
                    "term": t,
                    "doc_freq": df,
                    "mention_rate": round((df / max(1, month_totals[ym])) * 1000.0, 2),
                }
                for t, df in month_docs[ym].most_common(8)
            ],
        }
        for ym in all_months
    ]

    lifecycle: list[dict[str, Any]] = []
    lc_periods = all_months if len(all_months) >= 2 else all_weeks
    lc_docs = month_docs if len(all_months) >= 2 else week_docs
    for term in top_pool[:25]:
        active_idx = [i for i, p in enumerate(lc_periods) if lc_docs[p].get(term, 0) > 0]
        if not active_idx:
            continue
        first_i, last_i = active_idx[0], active_idx[-1]
        peak_i = max(active_idx, key=lambda i: (lc_docs[lc_periods[i]][term], -i))
        gaps = [lc_periods[i] for i in range(first_i, last_i + 1) if i not in active_idx]
        if gaps and last_i == len(lc_periods) - 1:
            stage = "revived"
        elif first_i == len(lc_periods) - 1:
            stage = "emerging"
        elif peak_i == len(lc_periods) - 1:
            stage = "peaking"
        elif last_i < len(lc_periods) - 1:
            stage = "fading"
        else:
            stage = "sustained"
        lifecycle.append(
            {
                "term": term,
                "total_doc_freq": global_df[term],
                "first_period": lc_periods[first_i],
                "peak_period": lc_periods[peak_i],
                "last_period": lc_periods[last_i],
                "active_period_count": len(active_idx),
                "gap_periods": gaps,
                "stage": stage,
            }
        )

    ranked_cooccur = rank_candidates(
        [
            RankCandidate(
                canonical_key=f"{a}|{b}",
                primary_value=float(cnt),
                first_ts_ms=cooccur_first_ts[(a, b)],
                payload={
                    "term_a": a,
                    "term_b": b,
                    "co_count": cnt,
                    "unique_users": len(cooccur_users[(a, b)]),
                    "jaccard": round(cnt / max(1, global_df[a] + global_df[b] - cnt), 4),
                },
            )
            for (a, b), cnt in cooccur_counts.items()
            if cnt >= 3 and len(cooccur_users[(a, b)]) >= 2
        ],
        top_n=25,
    )

    nw = discover_new_words(newword_inputs, lexicon=ctx.compiled_lexicon(), top_n=40)
    nw_avail = (
        AvailabilityStatus.OK if nw.sufficient_corpus else AvailabilityStatus.INSUFFICIENT_SAMPLE
    )
    overall_avail = (
        AvailabilityStatus.OK if analyzable_total >= 50 else AvailabilityStatus.INSUFFICIENT_SAMPLE
    )

    return MetricResult(
        metric_id="topic.trends",
        availability=overall_avail,
        data={
            "analyzable_text_count": analyzable_total,
            "daily": daily_block,
            "weekly": weekly_block,
            "monthly": monthly_block,
            "migration": migration,
            "lifecycle": lifecycle,
            "cooccur": [
                {"rank": item.rank, "is_tied": item.is_tied, **item.payload}
                for item in ranked_cooccur.items
            ],
            "proper": {
                "availability": nw_avail.value,
                "sufficient_corpus": nw.sufficient_corpus,
                "min_corpus": 200,
                "candidates": [
                    {
                        "term": c.term,
                        "tf": c.tf,
                        "unique_users": c.unique_users,
                        "active_days": c.active_days,
                        "pmi": c.pmi,
                        "left_entropy": c.left_entropy,
                        "right_entropy": c.right_entropy,
                        "min_entropy": c.min_entropy,
                        "score": c.score,
                        "is_mixed": c.is_mixed,
                        "sample_msg_ids": list(c.sample_msg_ids),
                    }
                    for c in nw.candidates
                ],
            },
        },
        denominators={"analyzable_text_message_count": analyzable_total},
        diagnostic_reason=(
            None if overall_avail == AvailabilityStatus.OK else "全群可分析文本不足 50 条"
        ),
    )


@register_metric(
    metric_id="topic.qa_links",
    domain="topic",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on_lexicon=True,
    min_sample=1,
    evidence_tier=EvidenceTier.ALGORITHMIC_INFERENCE,
    algorithm_version=_ALG_VER,
)
def compute_topic_qa_links(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Suspected questions (3 explicit outcomes, never 'solved') and body vs card link classes."""
    valid = ctx.valid_messages()
    tokens_per_msg = ctx.analyzed_tokens()
    if not valid:
        return MetricResult(
            metric_id="topic.qa_links",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    q_total = 0
    direct_reply_cnt = 0
    subsequent_other_cnt = 0
    inferred_relevant_cnt = 0
    question_samples: list[dict[str, Any]] = []

    n = len(valid)
    for idx, (msg, toks) in enumerate(zip(valid, tokens_per_msg, strict=True)):
        if not msg.has_analyzable_text or not is_suspected_question(msg.clean_text):
            continue
        q_total += 1
        q_tok_set = set(toks)
        has_direct = False
        has_subsequent = False
        has_relevant = False

        for j in range(idx + 1, min(n, idx + 41)):
            nxt = valid[j]
            if nxt.ts_ms - msg.ts_ms > _QA_REPLY_WINDOW_MS:
                break
            if nxt.member_key == msg.member_key:
                continue
            has_subsequent = True
            if nxt.reply_to_msg_id == msg.msg_id:
                has_direct = True
                has_relevant = True
                break
            if q_tok_set and (q_tok_set & set(tokens_per_msg[j])):
                has_relevant = True

        if has_direct:
            direct_reply_cnt += 1
        if has_subsequent:
            subsequent_other_cnt += 1
        if has_relevant:
            inferred_relevant_cnt += 1

        if len(question_samples) < 15:
            question_samples.append(
                {
                    "msg_id": str(msg.msg_id),
                    "member_key": str(msg.member_key),
                    "ts_ms": msg.ts_ms,
                    "has_direct_reply": has_direct,
                    "has_subsequent_other": has_subsequent,
                    "has_inferred_relevant": has_relevant,
                }
            )

    body_cats: Counter[str] = Counter()
    body_unknown: Counter[str] = Counter()
    card_cats: Counter[str] = Counter()
    card_unknown: Counter[str] = Counter()
    filtered_hosting = 0

    for msg in valid:
        for u in msg.urls:
            classified = classify_url(u)
            if classified is None:
                filtered_hosting += 1
                continue
            cat, dom = classified
            body_cats[cat] += 1
            if cat == "unknown":
                body_unknown[dom] += 1

        for u in extract_card_urls(msg):
            classified = classify_url(u)
            if classified is None:
                filtered_hosting += 1
                continue
            cat, dom = classified
            card_cats[cat] += 1
            if cat == "unknown":
                card_unknown[dom] += 1

    q_denom = max(1, q_total)
    return MetricResult(
        metric_id="topic.qa_links",
        availability=AvailabilityStatus.OK,
        data={
            "questions": {
                "suspected_count": q_total,
                "direct_reply_count": direct_reply_cnt,
                "direct_reply_rate": round(direct_reply_cnt / q_denom, 4) if q_total else 0.0,
                "subsequent_other_count": subsequent_other_cnt,
                "subsequent_other_rate": (
                    round(subsequent_other_cnt / q_denom, 4) if q_total else 0.0
                ),
                "inferred_relevant_count": inferred_relevant_cnt,
                "inferred_relevant_rate": (
                    round(inferred_relevant_cnt / q_denom, 4) if q_total else 0.0
                ),
                "window_minutes": 30,
                "disclaimer": _QA_DISCLAIMER,
                "samples": question_samples,
            },
            "link_types": {
                "body_total": sum(body_cats.values()),
                "body_by_category": [
                    {"category": k, "count": v} for k, v in body_cats.most_common()
                ],
                "body_unknown_domains": [
                    {"domain": d, "count": c} for d, c in body_unknown.most_common(15)
                ],
                "card_total": sum(card_cats.values()),
                "card_by_category": [
                    {"category": k, "count": v} for k, v in card_cats.most_common()
                ],
                "card_unknown_domains": [
                    {"domain": d, "count": c} for d, c in card_unknown.most_common(15)
                ],
                "filtered_resource_hosting_count": filtered_hosting,
            },
        },
        denominators={"valid_message_count": len(valid), "suspected_questions": q_total},
    )
