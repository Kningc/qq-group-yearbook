"""Group overview, data quality diagnostics (Class-A), and local asset coverage (Class-B)."""

from __future__ import annotations

from collections import defaultdict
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
from app.measure.context import AssetDiagnosticMeasureContext, FactMeasureContext
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric


@register_metric(
    metric_id="group.overview",
    domain="group",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_group_overview(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Six-layer message funnel, calendar/active coverage span, speakers, and dual daily avgs."""
    counts = ctx.counts()
    valid = ctx.valid_messages()

    if not valid:
        avail = (
            AvailabilityStatus.VALID_ZERO
            if counts.unique_message_count > 0
            else AvailabilityStatus.NOT_APPLICABLE
        )
        return MetricResult(
            metric_id="group.overview",
            availability=avail,
            data={
                "group_name": ctx.group.group_name,
                "timezone": ctx.filters.timezone,
                "funnel": counts.model_dump(mode="json"),
                "speaker_count": 0,
                "total_chars": 0,
                "avg_chars_per_valid": 0.0,
                "avg_chars_per_analyzable_text": 0.0,
                "first_ts_ms": None,
                "last_ts_ms": None,
                "span_calendar_days": 0,
                "elapsed_days": 0,
                "active_days": 0,
                "avg_per_calendar_day": 0.0,
                "avg_per_active_day": 0.0,
                "avg_per_speaker": 0.0,
                "active_rate_note": (
                    "仅含观察到的发言人数，缺少全群总人数，不计算潜水率或全群参与率"
                ),
            },
            denominators={"valid_message_count": 0, "span_calendar_days": 0, "active_days": 0},
        )

    speakers = {m.member_key for m in valid}
    time_parts = ctx.valid_time_parts()
    active_dates = {tp[0] for tp in time_parts}
    first_ts = valid[0].ts_ms
    last_ts = valid[-1].ts_ms
    first_date = time_parts[0][0]
    last_date = time_parts[-1][0]
    elapsed_days = (last_date - first_date).days
    span_calendar_days = elapsed_days + 1
    active_days = len(active_dates)

    total_chars = sum(m.char_count for m in valid)
    valid_cnt = len(valid)
    analyzable_cnt = counts.analyzable_text_message_count

    return MetricResult(
        metric_id="group.overview",
        availability=AvailabilityStatus.OK,
        data={
            "group_name": ctx.group.group_name,
            "timezone": ctx.filters.timezone,
            "funnel": counts.model_dump(mode="json"),
            "speaker_count": len(speakers),
            "total_chars": total_chars,
            "avg_chars_per_valid": round(total_chars / valid_cnt, 2),
            "avg_chars_per_analyzable_text": (
                round(total_chars / analyzable_cnt, 2) if analyzable_cnt > 0 else 0.0
            ),
            "first_ts_ms": first_ts,
            "last_ts_ms": last_ts,
            "first_date": first_date.isoformat(),
            "last_date": last_date.isoformat(),
            "span_calendar_days": span_calendar_days,
            "elapsed_days": elapsed_days,
            "active_days": active_days,
            "avg_per_calendar_day": round(valid_cnt / span_calendar_days, 2),
            "avg_per_active_day": round(valid_cnt / active_days, 2) if active_days > 0 else 0.0,
            "avg_per_speaker": round(valid_cnt / len(speakers), 2) if speakers else 0.0,
            "active_rate_note": "仅含观察到的发言人数，缺少全群总人数，不计算潜水率或全群参与率",
            "export_provenance": ctx.import_diagnostics.get("export_provenance", []),
        },
        denominators={
            "valid_message_count": valid_cnt,
            "analyzable_text_message_count": analyzable_cnt,
            "span_calendar_days": span_calendar_days,
            "active_days": active_days,
            "speaker_count": len(speakers),
        },
    )


@register_metric(
    metric_id="qa.diagnostics",
    domain="qa",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_qa_diagnostics(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Sequence gaps, reply resolution, field coverage, and system/recalled diagnostics."""
    all_msgs = ctx.all_messages()
    valid = ctx.valid_messages()
    counts = ctx.counts()

    if not all_msgs:
        return MetricResult(
            metric_id="qa.diagnostics",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="当前数据集无消息记录",
        )

    seq_nums = [m.seq_num for m in all_msgs if m.seq_num is not None]
    seq_min = min(seq_nums) if seq_nums else None
    seq_max = max(seq_nums) if seq_nums else None
    unique_seqs = len(set(seq_nums))
    seq_gap_count = (
        max(0, (seq_max - seq_min + 1) - unique_seqs)
        if (seq_min is not None and seq_max is not None)
        else 0
    )

    out_of_order_same_sec = ctx.dataset_view.count_same_second_seq_inversions(
        member_keys=ctx.filters.member_keys,
        elem_types=ctx.filters.elem_types,
    )

    # Reply resolution inside current Dataset (cross_window checks time bounds ONLY)
    ds = ctx.dataset_view.dataset
    win_start = ds.start_ts_ms
    win_end = ds.end_ts_ms
    reply_msgs = [m for m in valid if m.reply_to_msg_id is not None]
    resolved_replies = 0
    self_replies = 0
    unresolved_replies = 0
    cross_window_replies = 0
    local_map = {m.msg_id: m for m in all_msgs}
    for m in reply_msgs:
        assert m.reply_to_msg_id is not None
        ref = local_map.get(m.reply_to_msg_id)
        if ref is None:
            ref = ctx.dataset_view.get_message(m.reply_to_msg_id)
        if ref is None:
            unresolved_replies += 1
        else:
            resolved_replies += 1
            if (win_start is not None and ref.ts_ms < win_start) or (
                win_end is not None and ref.ts_ms > win_end
            ):
                cross_window_replies += 1
            if ref.member_key == m.member_key:
                self_replies += 1

    # Also cross-check cross_window edges from interaction view
    all_edges = ctx.interactions(InteractionScope.ALL)
    edge_cross_window = sum(1 for e in all_edges if e.via_reply and e.cross_window)
    cross_window_replies = max(cross_window_replies, edge_cross_window)

    # Element field coverage checks
    video_count = 0
    video_valid_duration = 0
    audio_count = 0
    audio_valid_duration = 0
    json_card_count = 0
    json_card_readable = 0
    for m in valid:
        for e in m.elements:
            if e.elem_type == ElementType.VIDEO:
                video_count += 1
                if e.duration is not None and e.duration > 0:
                    video_valid_duration += 1
            elif e.elem_type == ElementType.AUDIO:
                audio_count += 1
                if e.duration is not None and e.duration > 0:
                    audio_valid_duration += 1
            elif e.elem_type == ElementType.JSON:
                json_card_count += 1
                if e.app_name or e.url or e.extra_json.get("title"):
                    json_card_readable += 1

    video_dur_avail = (
        AvailabilityStatus.NOT_APPLICABLE
        if video_count == 0
        else (
            AvailabilityStatus.OK if video_valid_duration > 0 else AvailabilityStatus.MISSING_FIELD
        )
    )
    audio_avail = (
        AvailabilityStatus.NOT_APPLICABLE
        if audio_count == 0
        else (AvailabilityStatus.INSUFFICIENT_SAMPLE if audio_count < 5 else AvailabilityStatus.OK)
    )

    system_cnt = sum(1 for m in all_msgs if m.is_system)
    recalled_cnt = sum(1 for m in all_msgs if m.is_recalled)
    invalid_union = sum(1 for m in all_msgs if not m.is_valid)
    members = ctx.members()
    missing_uid_members = sum(1 for m in members if not m.uid)
    missing_uin_members = sum(1 for m in members if not m.uin)

    reply_total = len(reply_msgs)
    reply_rate = round(resolved_replies / reply_total, 4) if reply_total > 0 else None

    return MetricResult(
        metric_id="qa.diagnostics",
        availability=AvailabilityStatus.OK,
        data={
            "seq_min": seq_min,
            "seq_max": seq_max,
            "seq_gap_count": seq_gap_count,
            "out_of_order_same_second_count": out_of_order_same_sec,
            "total_reply_msgs": reply_total,
            "resolved_reply_msgs": resolved_replies,
            "self_reply_count": self_replies,
            "unresolved_reply_count": unresolved_replies,
            "cross_window_reply_count": cross_window_replies,
            "reply_resolution_rate": reply_rate,
            "system_count": system_cnt,
            "recalled_count": recalled_cnt,
            "invalid_union_count": invalid_union,
            "system_share": round(system_cnt / len(all_msgs), 4),
            "video_count": video_count,
            "video_valid_duration_count": video_valid_duration,
            "video_duration_availability": video_dur_avail.value,
            "audio_count": audio_count,
            "audio_valid_duration_count": audio_valid_duration,
            "audio_availability": audio_avail.value,
            "json_card_count": json_card_count,
            "json_card_readable_count": json_card_readable,
            "json_card_readability_rate": (
                round(json_card_readable / json_card_count, 4) if json_card_count > 0 else None
            ),
            "missing_uid_members": missing_uid_members,
            "missing_uin_members": missing_uin_members,
            "malformed_record_count": counts.malformed_record_count,
            "duplicate_record_count": counts.duplicate_record_count,
            "conflict_count": int(ctx.import_diagnostics.get("conflict_count", 0)),
        },
        denominators={
            "unique_message_count": len(all_msgs),
            "valid_message_count": len(valid),
            "total_reply_msgs": reply_total,
        },
        coverage_ratio=reply_rate,
    )


def _compute_subtype_coverage(
    elems_by_md5: dict[str, tuple[int, int]],
    total_sends: int,
    avail_map: dict[str, tuple[bool, bool]],
    top_n: int = 10,
) -> dict[str, Any]:
    """Compute send / unique MD5 / Top-N coverage rates using deterministic Class-A rank order."""
    if total_sends == 0:
        return {
            "availability": AvailabilityStatus.NOT_APPLICABLE.value,
            "send_total": 0,
            "send_hit": 0,
            "send_coverage_rate": 0.0,
            "unique_md5_total": 0,
            "unique_md5_hit": 0,
            "unique_md5_coverage_rate": 0.0,
            "top_n": top_n,
            "top_n_total": 0,
            "top_n_hit": 0,
            "top_n_coverage_rate": 0.0,
            "backfilled_send_count": 0,
            "backfilled_unique_md5_count": 0,
            "top_items": [],
        }

    send_hit = 0
    unique_hit = 0
    backfilled_sends = 0
    backfilled_unique = 0

    candidates: list[RankCandidate[dict[str, Any]]] = []
    for md5, (cnt, first_ts) in elems_by_md5.items():
        exists, is_backfill = avail_map.get(md5, (False, False))
        if exists:
            send_hit += cnt
            unique_hit += 1
            if is_backfill:
                backfilled_sends += cnt
                backfilled_unique += 1
        candidates.append(
            RankCandidate(
                canonical_key=md5,
                primary_value=float(cnt),
                first_ts_ms=first_ts,
                payload={
                    "md5": md5,
                    "count": cnt,
                    "local_available": exists,
                    "backfilled": is_backfill,
                },
            )
        )

    ranked = rank_candidates(candidates, top_n=top_n)
    top_total = len(ranked.items)
    top_hit = sum(1 for item in ranked.items if bool(item.payload["local_available"]))
    unique_total = len(elems_by_md5)

    return {
        "availability": AvailabilityStatus.OK.value,
        "send_total": total_sends,
        "send_hit": send_hit,
        "send_coverage_rate": round(send_hit / total_sends, 6) if total_sends > 0 else 0.0,
        "unique_md5_total": unique_total,
        "unique_md5_hit": unique_hit,
        "unique_md5_coverage_rate": round(unique_hit / unique_total, 6)
        if unique_total > 0
        else 0.0,
        "top_n": top_n,
        "top_n_total": top_total,
        "top_n_hit": top_hit,
        "top_n_coverage_rate": round(top_hit / top_total, 6) if top_total > 0 else 0.0,
        "has_cutoff_tie": ranked.has_cutoff_tie,
        "backfilled_send_count": backfilled_sends,
        "backfilled_unique_md5_count": backfilled_unique,
        "top_items": [
            {
                "rank": item.rank,
                "md5": item.canonical_key,
                "count": int(item.primary_value),
                "first_ts_ms": item.first_ts_ms,
                "is_tied": item.is_tied,
                "local_available": bool(item.payload["local_available"]),
                "backfilled": bool(item.payload["backfilled"]),
            }
            for item in ranked.items
        ],
    }


@register_metric(
    metric_id="qa.local_assets",
    domain="qa",
    layer=MetricLayer.L1,
    metric_class=MetricClass.ASSET_AVAILABILITY,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_qa_local_assets(ctx: AssetDiagnosticMeasureContext) -> MetricResult[dict[str, Any]]:
    """Class-B live local `resources/` three-ratio availability diagnostics (never alters ranks)."""
    valid = ctx.valid_messages()
    by_sub: dict[str, dict[str, list[int]]] = {
        "sticker": defaultdict(lambda: [0, 0]),
        "photo": defaultdict(lambda: [0, 0]),
    }
    send_totals = {"sticker": 0, "photo": 0}
    all_md5s: set[str] = set()

    for m in valid:
        for e in m.elements:
            if e.elem_type != ElementType.IMAGE:
                continue
            st = e.sub_type if e.sub_type in ("sticker", "photo") else None
            if st is None:
                continue
            send_totals[st] += 1
            if not e.md5:
                continue
            md5 = e.md5.lower()
            all_md5s.add(md5)
            entry = by_sub[st][md5]
            if entry[0] == 0:
                entry[1] = m.ts_ms
            else:
                entry[1] = min(entry[1], m.ts_ms)
            entry[0] += 1

    if not all_md5s:
        return MetricResult(
            metric_id="qa.local_assets",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            data={
                "sticker": _compute_subtype_coverage({}, 0, {}),
                "photo": _compute_subtype_coverage({}, 0, {}),
            },
            diagnostic_reason="当前数据集不含带有效 MD5 的图片或贴纸",
        )

    avail_map = ctx.asset_resolver.resolve_batch_availability(
        ctx.group.group_id,
        sorted(all_md5s),
        dataset_import_ids=ctx.dataset_view.dataset.import_ids,
    )

    sticker_cov = _compute_subtype_coverage(
        {k: (v[0], v[1]) for k, v in by_sub["sticker"].items()},
        send_totals["sticker"],
        avail_map,
        top_n=10,
    )
    photo_cov = _compute_subtype_coverage(
        {k: (v[0], v[1]) for k, v in by_sub["photo"].items()},
        send_totals["photo"],
        avail_map,
        top_n=10,
    )

    total_sends = send_totals["sticker"] + send_totals["photo"]
    total_hits = int(sticker_cov["send_hit"]) + int(photo_cov["send_hit"])
    overall_rate = round(total_hits / total_sends, 4) if total_sends > 0 else 0.0
    avail_status = AvailabilityStatus.OK if total_hits > 0 else AvailabilityStatus.VALID_ZERO

    return MetricResult(
        metric_id="qa.local_assets",
        availability=avail_status,
        data={
            "metric_class": MetricClass.ASSET_AVAILABILITY.value,
            "note": (
                "B 类本地资产可用性指标随磁盘 resources/ 实时重算，绝不改变 A 类统计数值或排行名次"
            ),
            "sticker": sticker_cov,
            "photo": photo_cov,
            "overall_send_total": total_sends,
            "overall_send_hit": total_hits,
            "overall_send_coverage_rate": overall_rate,
        },
        denominators={
            "sticker_send_total": send_totals["sticker"],
            "photo_send_total": send_totals["photo"],
        },
        coverage_ratio=overall_rate,
    )
