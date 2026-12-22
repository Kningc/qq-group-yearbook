"""M2.3 Group Rhythm Segmentation via deterministic L2 binary segmentation (ADR-003 §2.5).

Gates: span_calendar_days >= 30 AND active_days >= 15 (otherwise INSUFFICIENT_SAMPLE).
Classifies segments into burst / steady / quiet / revival.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.enums import AvailabilityStatus

SEG_MIN_SPAN_DAYS = 30
SEG_MIN_ACTIVE_DAYS = 15
SEG_MIN_LEN = 7
SEG_MAX_SEGMENTS = 6


@dataclass(frozen=True)
class RhythmSegment:
    segment_index: int
    label: str  # "burst" | "steady" | "quiet" | "revival"
    label_zh: str
    start_date: str
    end_date: str
    day_count: int
    active_days: int
    total_messages: int
    avg_daily_messages: float
    ratio_to_overall: float


@dataclass(frozen=True)
class RhythmSegmentationResult:
    availability: AvailabilityStatus
    span_calendar_days: int
    active_days: int
    overall_avg_daily: float
    segments: list[RhythmSegment]
    diagnostic_reason: str | None = None


_LABEL_ZH = {
    "burst": "爆发期",
    "steady": "平稳期",
    "quiet": "沉寂期",
    "revival": "复兴期",
}


def _sse(values: Sequence[float], start: int, end: int) -> float:
    n = end - start
    if n <= 1:
        return 0.0
    mean = sum(values[start:end]) / n
    return sum((values[i] - mean) ** 2 for i in range(start, end))


def detect_rhythm_segments(
    calendar: Sequence[dict[str, Any]],
) -> RhythmSegmentationResult:
    """Detect change-points over continuous daily counts and label burst/steady/quiet/revival."""
    span_days = len(calendar)
    active_days = sum(1 for row in calendar if int(row.get("count", 0)) > 0)
    counts = [float(row.get("count", 0)) for row in calendar]
    overall_avg = (sum(counts) / span_days) if span_days > 0 else 0.0

    if span_days < SEG_MIN_SPAN_DAYS or active_days < SEG_MIN_ACTIVE_DAYS:
        return RhythmSegmentationResult(
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            span_calendar_days=span_days,
            active_days=active_days,
            overall_avg_daily=round(overall_avg, 2),
            segments=[],
            diagnostic_reason=(
                f"当前覆盖 {span_days} 自然日 / {active_days} 活跃日，"
                f"低于分段门槛（需 ≥{SEG_MIN_SPAN_DAYS} 自然日且 ≥{SEG_MIN_ACTIVE_DAYS} 活跃日）"
            ),
        )

    var_all = sum((x - overall_avg) ** 2 for x in counts) / span_days
    # Penalty beta = 2 * sigma^2 * ln(T)
    penalty = 2.0 * max(1.0, var_all) * math.log(max(2, span_days))

    # Deterministic greedy binary segmentation up to SEG_MAX_SEGMENTS
    boundaries: list[int] = [0, span_days]
    while len(boundaries) - 1 < SEG_MAX_SEGMENTS:
        best_gain = 0.0
        best_split = -1
        for idx in range(len(boundaries) - 1):
            lo, hi = boundaries[idx], boundaries[idx + 1]
            if hi - lo < 2 * SEG_MIN_LEN:
                continue
            parent_sse = _sse(counts, lo, hi)
            for cut in range(lo + SEG_MIN_LEN, hi - SEG_MIN_LEN + 1):
                gain = parent_sse - (_sse(counts, lo, cut) + _sse(counts, cut, hi))
                if gain > best_gain:
                    best_gain = gain
                    best_split = cut
        if best_split < 0 or best_gain < penalty:
            break
        boundaries.append(best_split)
        boundaries.sort()

    segments: list[RhythmSegment] = []
    prev_label = ""
    prev_avg = overall_avg

    for seg_i in range(len(boundaries) - 1):
        lo, hi = boundaries[seg_i], boundaries[seg_i + 1]
        sub = calendar[lo:hi]
        tot = sum(int(r.get("count", 0)) for r in sub)
        act = sum(1 for r in sub if int(r.get("count", 0)) > 0)
        avg = tot / max(1, len(sub))
        ratio = avg / overall_avg if overall_avg > 0 else 1.0

        if prev_label == "quiet" and avg >= max(overall_avg * 0.85, prev_avg * 1.35):
            lbl = "revival"
        elif ratio >= 1.45:
            lbl = "burst"
        elif ratio <= 0.55:
            lbl = "quiet"
        else:
            lbl = "steady"

        segments.append(
            RhythmSegment(
                segment_index=seg_i + 1,
                label=lbl,
                label_zh=_LABEL_ZH[lbl],
                start_date=str(sub[0]["date"]),
                end_date=str(sub[-1]["date"]),
                day_count=len(sub),
                active_days=act,
                total_messages=tot,
                avg_daily_messages=round(avg, 2),
                ratio_to_overall=round(ratio, 3),
            )
        )
        prev_label = lbl
        prev_avg = avg

    return RhythmSegmentationResult(
        availability=AvailabilityStatus.OK,
        span_calendar_days=span_days,
        active_days=active_days,
        overall_avg_daily=round(overall_avg, 2),
        segments=segments,
    )
