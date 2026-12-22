"""Time rhythm (24x7 heatmap, calendar, peaks) and group life activity L1 metrics (Class-A)."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from app.domain.enums import AvailabilityStatus, EvidenceTier, MetricClass, MetricLayer
from app.domain.metrics import MetricResult
from app.measure.context import FactMeasureContext
from app.measure.ranking import RankCandidate, rank_candidates
from app.measure.registry import register_metric

_WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_SILENCE_MIN_MS = 6 * 3600 * 1000  # 6 hours


def _gini(values: list[int]) -> float:
    n = len(values)
    if n == 0:
        return 0.0
    total = sum(values)
    if total == 0:
        return 0.0
    ordered = sorted(values)
    weighted = sum((idx + 1) * v for idx, v in enumerate(ordered))
    return round((2.0 * weighted) / (n * total) - (n + 1.0) / n, 4)


@register_metric(
    metric_id="time.rhythm",
    domain="time",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_time_rhythm(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """24x7 heatmap, hourly/weekday/monthly distributions, period splits, and peak windows."""
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="time.rhythm",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    tz = ctx.tz
    heatmap: list[list[int]] = [[0] * 24 for _ in range(7)]
    hourly = [0] * 24
    weekday = [0] * 7
    monthly_counts: Counter[str] = Counter()
    monthly_days: dict[str, set[date]] = defaultdict(set)
    monthly_speakers: dict[str, set[str]] = defaultdict(set)
    hour_buckets: dict[int, list[int]] = {}  # hour_epoch -> [count, first_ts_ms]
    hour_speakers: dict[int, set[str]] = defaultdict(set)

    periods = {
        "night": 0,  # 00-05
        "early": 0,  # 06-08
        "morning": 0,  # 09-11
        "lunch": 0,  # 12-13
        "afternoon": 0,  # 14-17
        "evening": 0,  # 18-23
    }
    weekend_count = 0
    workday_count = 0

    time_parts = ctx.valid_time_parts()
    first_date = time_parts[0][0]
    last_date = time_parts[-1][0]

    # Count actual calendar occurrences per weekday for unbiased weekday averages
    weekday_calendar_occ = [0] * 7
    cur_d = first_date
    while cur_d <= last_date:
        weekday_calendar_occ[cur_d.weekday()] += 1
        cur_d += timedelta(days=1)

    for m, (m_date, wd, hr, month_key) in zip(valid, time_parts, strict=True):
        heatmap[wd][hr] += 1
        hourly[hr] += 1
        weekday[wd] += 1

        monthly_counts[month_key] += 1
        monthly_days[month_key].add(m_date)
        monthly_speakers[month_key].add(str(m.member_key))

        if 0 <= hr <= 5:
            periods["night"] += 1
        elif 6 <= hr <= 8:
            periods["early"] += 1
        elif 9 <= hr <= 11:
            periods["morning"] += 1
        elif 12 <= hr <= 13:
            periods["lunch"] += 1
        elif 14 <= hr <= 17:
            periods["afternoon"] += 1
        else:
            periods["evening"] += 1

        if wd >= 5:
            weekend_count += 1
        else:
            workday_count += 1

        hr_epoch = m.ts_ms // 3_600_000
        if hr_epoch not in hour_buckets:
            hour_buckets[hr_epoch] = [1, m.ts_ms]
        else:
            hour_buckets[hr_epoch][0] += 1
        hour_speakers[hr_epoch].add(str(m.member_key))

    # Non-overlapping top 1-hour golden windows (minimum 2 hours separation)
    ranked_hours = rank_candidates(
        [
            RankCandidate(
                canonical_key=str(hr_ep),
                primary_value=float(info[0]),
                first_ts_ms=info[1],
                payload={
                    "hour_epoch": hr_ep,
                    "count": info[0],
                    "unique_speakers": len(hour_speakers[hr_ep]),
                },
            )
            for hr_ep, info in hour_buckets.items()
        ]
    )
    golden_windows: list[dict[str, Any]] = []
    chosen_epochs: list[int] = []
    for item in ranked_hours.items:
        ep = int(item.payload["hour_epoch"])
        if any(abs(ep - prev) <= 1 for prev in chosen_epochs):
            continue
        chosen_epochs.append(ep)
        start_ms = ep * 3_600_000
        end_ms = start_ms + 3_600_000 - 1
        label = datetime.fromtimestamp(start_ms / 1000.0, tz=tz).strftime("%Y-%m-%d %H:00")
        golden_windows.append(
            {
                "label": label,
                "start_ts_ms": start_ms,
                "end_ts_ms": end_ms,
                "count": int(item.primary_value),
                "unique_speakers": int(item.payload["unique_speakers"]),
                "drilldown_query": {"start_ts_ms": start_ms, "end_ts_ms": end_ms},
            }
        )
        if len(golden_windows) >= 5:
            break

    total = len(valid)
    monthly = [
        {
            "month": mk,
            "count": monthly_counts[mk],
            "active_days": len(monthly_days[mk]),
            "unique_speakers": len(monthly_speakers[mk]),
        }
        for mk in sorted(monthly_counts.keys())
    ]

    weekday_stats = [
        {
            "weekday": wd,
            "label": _WEEKDAY_LABELS[wd],
            "count": weekday[wd],
            "calendar_occurrences": weekday_calendar_occ[wd],
            "avg_per_occurrence": (
                round(weekday[wd] / weekday_calendar_occ[wd], 2)
                if weekday_calendar_occ[wd] > 0
                else 0.0
            ),
        }
        for wd in range(7)
    ]

    return MetricResult(
        metric_id="time.rhythm",
        availability=AvailabilityStatus.OK,
        data={
            "timezone": ctx.filters.timezone,
            "heatmap_24x7": heatmap,
            "hourly": hourly,
            "weekday": weekday_stats,
            "monthly": monthly,
            "periods": {k: {"count": v, "share": round(v / total, 4)} for k, v in periods.items()},
            "weekend": {
                "weekend_count": weekend_count,
                "workday_count": workday_count,
                "weekend_share": round(weekend_count / total, 4),
            },
            "golden_windows": golden_windows,
            "peak_hour": max(range(24), key=lambda h: (hourly[h], -h)),
        },
        denominators={"valid_message_count": total},
    )


def _local_day_bounds(d: date, tz: Any) -> tuple[int, int]:
    """Compute exact DST-aware local midnight-to-next-midnight-minus-1ms bounds."""
    next_d = d + timedelta(days=1)
    start_ms = int(datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=tz).timestamp() * 1000)
    end_ms = (
        int(datetime(next_d.year, next_d.month, next_d.day, 0, 0, 0, tzinfo=tz).timestamp() * 1000)
        - 1
    )
    return start_ms, end_ms


@register_metric(
    metric_id="time.daily",
    domain="time",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_time_daily(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Continuous natural-day calendar (empty days filled with 0), busiest day & busiest minute."""
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="time.daily",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    tz = ctx.tz
    day_counts: Counter[date] = Counter()
    day_speakers: dict[date, set[str]] = defaultdict(set)
    day_first_ts: dict[date, int] = {}
    day_bounds: dict[date, tuple[int, int]] = {}

    minute_counts: Counter[int] = Counter()
    minute_speakers: dict[int, set[str]] = defaultdict(set)
    minute_first_ts: dict[int, int] = {}

    time_parts = ctx.valid_time_parts()
    for m, (d, _wd, _hr, _ym) in zip(valid, time_parts, strict=True):
        day_counts[d] += 1
        day_speakers[d].add(str(m.member_key))
        if d not in day_first_ts:
            day_first_ts[d] = m.ts_ms
            day_bounds[d] = _local_day_bounds(d, tz)

        min_ep = m.ts_ms // 60_000
        minute_counts[min_ep] += 1
        minute_speakers[min_ep].add(str(m.member_key))
        if min_ep not in minute_first_ts:
            minute_first_ts[min_ep] = m.ts_ms

    first_date = time_parts[0][0]
    last_date = time_parts[-1][0]

    calendar: list[dict[str, Any]] = []
    cur = first_date
    while cur <= last_date:
        cnt = day_counts.get(cur, 0)
        start_ms, end_ms = day_bounds.get(cur) or _local_day_bounds(cur, tz)
        calendar.append(
            {
                "date": cur.isoformat(),
                "count": cnt,
                "active_speakers": len(day_speakers.get(cur, set())),
                "start_ts_ms": start_ms,
                "end_ts_ms": end_ms,
            }
        )
        cur += timedelta(days=1)

    ranked_days = rank_candidates(
        [
            RankCandidate(
                canonical_key=d.isoformat(),
                primary_value=float(cnt),
                first_ts_ms=day_first_ts[d],
                payload={"date": d.isoformat(), "bounds": day_bounds[d]},
            )
            for d, cnt in day_counts.items()
        ],
        top_n=10,
    )
    top_day = ranked_days.items[0]
    td_start, td_end = top_day.payload["bounds"]
    busiest_day = {
        "date": top_day.canonical_key,
        "count": int(top_day.primary_value),
        "active_speakers": len(day_speakers[date.fromisoformat(top_day.canonical_key)]),
        "first_ts_ms": top_day.first_ts_ms,
        "drilldown_query": {"start_ts_ms": td_start, "end_ts_ms": td_end},
    }

    ranked_mins = rank_candidates(
        [
            RankCandidate(
                canonical_key=str(m_ep),
                primary_value=float(cnt),
                first_ts_ms=minute_first_ts[m_ep],
                payload={"minute_epoch": m_ep},
            )
            for m_ep, cnt in minute_counts.items()
        ],
        top_n=5,
    )
    top_min = ranked_mins.items[0]
    min_ep = int(top_min.payload["minute_epoch"])
    min_start = min_ep * 60_000
    min_end = min_start + 60_000 - 1
    busiest_minute = {
        "minute": datetime.fromtimestamp(min_start / 1000.0, tz=tz).strftime("%Y-%m-%d %H:%M"),
        "ts_minute_ms": min_start,
        "count": int(top_min.primary_value),
        "unique_speakers": len(minute_speakers[min_ep]),
        "drilldown_query": {"start_ts_ms": min_start, "end_ts_ms": min_end},
    }

    return MetricResult(
        metric_id="time.daily",
        availability=AvailabilityStatus.OK,
        data={
            "timezone": ctx.filters.timezone,
            "span_calendar_days": len(calendar),
            "active_days": len(day_counts),
            "calendar": calendar,
            "busiest_day": busiest_day,
            "busiest_minute": busiest_minute,
            "top_days": [
                {
                    "rank": item.rank,
                    "date": item.canonical_key,
                    "count": int(item.primary_value),
                    "is_tied": item.is_tied,
                    "drilldown_query": {
                        "start_ts_ms": item.payload["bounds"][0],
                        "end_ts_ms": item.payload["bounds"][1],
                    },
                }
                for item in ranked_days.items
            ],
        },
        denominators={"span_calendar_days": len(calendar), "active_days": len(day_counts)},
    )


@register_metric(
    metric_id="life.activity",
    domain="life",
    layer=MetricLayer.L1,
    metric_class=MetricClass.FACT,
    depends_on=("time.daily",),
    min_sample=1,
    evidence_tier=EvidenceTier.RECORDED_FACT,
)
def compute_life_activity(ctx: FactMeasureContext) -> MetricResult[dict[str, Any]]:
    """Silence intervals, revival leaders, daily active people curve, and speech concentration."""
    valid = ctx.valid_messages()
    if not valid:
        return MetricResult(
            metric_id="life.activity",
            availability=AvailabilityStatus.NOT_APPLICABLE,
            diagnostic_reason="无有效发言记录",
        )

    daily_res = ctx.dep("time.daily")
    daily_data = daily_res.data or {}
    calendar = daily_data.get("calendar", [])

    # Silence intervals between consecutive valid messages
    gaps: list[dict[str, Any]] = []
    revival_counts: Counter[str] = Counter()
    revival_first_ts: dict[str, int] = {}

    for idx in range(1, len(valid)):
        prev_m = valid[idx - 1]
        curr_m = valid[idx]
        delta_ms = curr_m.ts_ms - prev_m.ts_ms
        if delta_ms >= _SILENCE_MIN_MS:
            reviver = str(curr_m.member_key)
            revival_counts[reviver] += 1
            if reviver not in revival_first_ts:
                revival_first_ts[reviver] = curr_m.ts_ms
            gaps.append(
                {
                    "start_ts_ms": prev_m.ts_ms,
                    "end_ts_ms": curr_m.ts_ms,
                    "duration_ms": delta_ms,
                    "duration_hours": round(delta_ms / 3_600_000.0, 2),
                    "reviver_member_key": reviver,
                    "reviver_msg_id": str(curr_m.msg_id),
                }
            )

    gaps.sort(
        key=lambda g: (-int(g["duration_ms"]), int(g["start_ts_ms"]), str(g["reviver_msg_id"]))
    )
    top_gaps = gaps[:10]

    ranked_revivers = rank_candidates(
        [
            RankCandidate(
                canonical_key=mk,
                primary_value=float(cnt),
                first_ts_ms=revival_first_ts[mk],
                payload={"member_key": mk, "revivals": cnt},
            )
            for mk, cnt in revival_counts.items()
        ],
        top_n=10,
    )

    member_counts = Counter(str(m.member_key) for m in valid)
    ordered_counts = sorted(member_counts.values(), reverse=True)
    total = len(valid)
    top1_share = round(ordered_counts[0] / total, 4) if ordered_counts else 0.0
    top3_share = round(sum(ordered_counts[:3]) / total, 4) if ordered_counts else 0.0
    top5_share = round(sum(ordered_counts[:5]) / total, 4) if ordered_counts else 0.0

    return MetricResult(
        metric_id="life.activity",
        availability=AvailabilityStatus.OK,
        data={
            "silence_threshold_hours": 6,
            "silence_gap_count": len(gaps),
            "longest_silence_hours": top_gaps[0]["duration_hours"] if top_gaps else 0.0,
            "top_silence_gaps": top_gaps,
            "revival_leaders": [
                {
                    "rank": item.rank,
                    "member_key": item.canonical_key,
                    "count": int(item.primary_value),
                    "is_tied": item.is_tied,
                }
                for item in ranked_revivers.items
            ],
            "daily_active_people": [
                {
                    "date": row["date"],
                    "active_speakers": row["active_speakers"],
                    "count": row["count"],
                }
                for row in calendar
            ],
            "concentration": {
                "speaker_count": len(member_counts),
                "top1_share": top1_share,
                "top3_share": top3_share,
                "top5_share": top5_share,
                "gini": _gini(ordered_counts),
            },
        },
        denominators={"valid_message_count": total, "speaker_count": len(member_counts)},
    )
