"""M2.3 L2 member participation trajectory swimlanes & group rhythm segmentation metrics."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from app.composite.segmentation import detect_rhythm_segments
from app.domain.enums import AvailabilityStatus, EvidenceTier, MetricClass, MetricLayer
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.registry import register_metric

_ALG_VER = "2.3.0"
RESTART_GAP_DAYS = 14


@register_metric(
    metric_id="life.trajectory",
    domain="life",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on=("time.daily",),
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
    supports_personal=True,
    algorithm_version=_ALG_VER,
)
def compute_life_trajectory(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Per-member participation swimlanes (first/continuous/intermittent/restarted/last)."""
    valid = ctx.valid_messages()
    time_parts = ctx.valid_time_parts()
    if not valid:
        return MetricResult(
            metric_id="life.trajectory",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    first_d = time_parts[0][0]
    last_d = time_parts[-1][0]
    total_span_days = max(1, (last_d - first_d).days + 1)

    # Weekly bin headers
    week_starts: list[date] = []
    cur = first_d
    while cur <= last_d:
        week_starts.append(cur)
        cur += timedelta(days=7)
    num_bins = len(week_starts)

    member_dates: dict[str, set[date]] = defaultdict(set)
    member_first_ts: dict[str, int] = {}
    member_last_ts: dict[str, int] = {}
    member_bins: dict[str, list[int]] = defaultdict(lambda: [0] * num_bins)
    member_totals: Counter[str] = Counter()

    for m, (m_date, _wd, _hr, _ym) in zip(valid, time_parts, strict=True):
        mk = str(m.member_key)
        member_totals[mk] += 1
        member_dates[mk].add(m_date)
        if mk not in member_first_ts:
            member_first_ts[mk] = m.ts_ms
        member_last_ts[mk] = m.ts_ms
        b_idx = min(num_bins - 1, (m_date - first_d).days // 7)
        member_bins[mk][b_idx] += 1

    lanes: list[dict[str, Any]] = []
    for mk, tot in sorted(
        member_totals.items(), key=lambda kv: (-kv[1], member_first_ts[kv[0]], kv[0])
    ):
        dates_sorted = sorted(member_dates[mk])
        max_gap = 0
        restart_dates: list[str] = []
        for i in range(1, len(dates_sorted)):
            gap = (dates_sorted[i] - dates_sorted[i - 1]).days - 1
            if gap > max_gap:
                max_gap = gap
            if gap >= RESTART_GAP_DAYS:
                restart_dates.append(dates_sorted[i].isoformat())

        span_ratio = ((dates_sorted[-1] - dates_sorted[0]).days + 1) / total_span_days
        active_bins = sum(1 for c in member_bins[mk] if c > 0)
        bin_ratio = active_bins / max(1, num_bins)

        if restart_dates:
            status = "restarted"
            status_zh = "沉寂重启"
        elif bin_ratio >= 0.7 and span_ratio >= 0.6:
            status = "continuous"
            status_zh = "持续活跃"
        elif (dates_sorted[0] - first_d).days > total_span_days * 0.5:
            status = "recent"
            status_zh = "后期加入"
        elif (last_d - dates_sorted[-1]).days > total_span_days * 0.4:
            status = "early_only"
            status_zh = "前期活跃"
        else:
            status = "intermittent"
            status_zh = "间歇参与"

        lanes.append(
            {
                "member_key": mk,
                "valid_message_count": tot,
                "active_days": len(dates_sorted),
                "first_date": dates_sorted[0].isoformat(),
                "last_date": dates_sorted[-1].isoformat(),
                "first_ts_ms": member_first_ts[mk],
                "last_ts_ms": member_last_ts[mk],
                "max_gap_days": max_gap,
                "restart_dates": restart_dates,
                "status": status,
                "status_zh": status_zh,
                "weekly_counts": member_bins[mk],
            }
        )

    return MetricResult(
        metric_id="life.trajectory",
        availability=AvailabilityStatus.OK,
        data={
            "week_labels": [d.isoformat() for d in week_starts],
            "span_calendar_days": total_span_days,
            "lanes": lanes,
        },
        denominators={"speaker_count": len(lanes), "span_calendar_days": total_span_days},
    )


@register_metric(
    metric_id="time.segmentation",
    domain="time",
    layer=MetricLayer.L2,
    metric_class=MetricClass.FACT,
    depends_on=("time.daily",),
    min_sample=30,
    evidence_tier=EvidenceTier.ALGORITHMIC_INFERENCE,
    algorithm_version=_ALG_VER,
)
def compute_time_segmentation(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Group rhythm change-point segmentation (burst/steady/quiet/revival; >=30d & >=15 active)."""
    daily = ctx.dep("time.daily").data or {}
    calendar = daily.get("calendar", [])
    seg = detect_rhythm_segments(calendar)
    return MetricResult(
        metric_id="time.segmentation",
        availability=seg.availability,
        data={
            "span_calendar_days": seg.span_calendar_days,
            "active_days": seg.active_days,
            "overall_avg_daily": seg.overall_avg_daily,
            "segments": [
                {
                    "segment_index": s.segment_index,
                    "label": s.label,
                    "label_zh": s.label_zh,
                    "start_date": s.start_date,
                    "end_date": s.end_date,
                    "day_count": s.day_count,
                    "active_days": s.active_days,
                    "total_messages": s.total_messages,
                    "avg_daily_messages": s.avg_daily_messages,
                    "ratio_to_overall": s.ratio_to_overall,
                }
                for s in seg.segments
            ],
        },
        denominators={
            "span_calendar_days": seg.span_calendar_days,
            "active_days": seg.active_days,
        },
        diagnostic_reason=seg.diagnostic_reason,
    )
