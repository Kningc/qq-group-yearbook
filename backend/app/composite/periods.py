"""Calendar-day period definitions for two-period comparison (ADR-004 §4)."""

from __future__ import annotations

import calendar
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from app.domain.errors import InvalidPeriodError


class PeriodPreset(StrEnum):
    HALVES = "halves"
    ADJACENT_MONTHS = "adjacent_months"
    ADJACENT_WEEKS = "adjacent_weeks"
    CUSTOM = "custom"


@dataclass(frozen=True)
class Period:
    """Inclusive local calendar-day range."""

    label: str
    start_date: date
    end_date: date

    def __post_init__(self) -> None:
        if self.start_date > self.end_date:
            raise InvalidPeriodError(
                "时段的开始日期不能晚于结束日期",
                details={"start_date": str(self.start_date), "end_date": str(self.end_date)},
            )

    @property
    def calendar_days(self) -> int:
        return (self.end_date - self.start_date).days + 1

    def bounds_ms(self, tz: ZoneInfo) -> tuple[int, int]:
        """Inclusive millisecond bounds; next-midnight arithmetic keeps DST days exact."""
        start = datetime.combine(self.start_date, time.min, tzinfo=tz)
        after = datetime.combine(self.end_date + timedelta(days=1), time.min, tzinfo=tz)
        return int(start.timestamp() * 1000), int(after.timestamp() * 1000) - 1

    def weekday_occurrences(self) -> list[int]:
        """How many Mondays..Sundays the period contains."""
        full, extra = divmod(self.calendar_days, 7)
        counts = [full] * 7
        for i in range(extra):
            counts[(self.start_date.weekday() + i) % 7] += 1
        return counts


@dataclass(frozen=True)
class PeriodOptions:
    """Which presets the recorded coverage can support."""

    coverage_start: date | None
    coverage_end: date | None
    complete_months: tuple[str, ...]
    complete_weeks: tuple[str, ...]
    available_presets: tuple[PeriodPreset, ...]

    @property
    def coverage_days(self) -> int:
        if self.coverage_start is None or self.coverage_end is None:
            return 0
        return (self.coverage_end - self.coverage_start).days + 1


def _month_range(ym: str) -> tuple[date, date]:
    y, m = (int(x) for x in ym.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def _complete_months(first: date, last: date) -> list[str]:
    result = []
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        key = f"{y:04d}-{m:02d}"
        start, end = _month_range(key)
        if first <= start and end <= last:
            result.append(key)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return result


def _complete_weeks(first: date, last: date) -> list[str]:
    monday = first + timedelta(days=(7 - first.weekday()) % 7)
    result = []
    while monday + timedelta(days=6) <= last:
        result.append(monday.isoformat())
        monday += timedelta(days=7)
    return result


def build_period_options(active_dates: Collection[date]) -> PeriodOptions:
    """Derive coverage and preset availability from days that contain valid messages."""
    if not active_dates:
        return PeriodOptions(None, None, (), (), (PeriodPreset.CUSTOM,))
    first, last = min(active_dates), max(active_dates)
    months, weeks = _complete_months(first, last), _complete_weeks(first, last)
    presets = [PeriodPreset.CUSTOM]
    if (last - first).days >= 1:
        presets.insert(0, PeriodPreset.HALVES)
    if len(months) >= 2:
        presets.append(PeriodPreset.ADJACENT_MONTHS)
    if len(weeks) >= 2:
        presets.append(PeriodPreset.ADJACENT_WEEKS)
    return PeriodOptions(first, last, tuple(months), tuple(weeks), tuple(presets))


def _pick_adjacent(units: tuple[str, ...], anchor: str | None, noun: str) -> tuple[str, str]:
    if len(units) < 2:
        raise InvalidPeriodError(f"记录中没有两个相邻的完整自然{noun}")
    if anchor is None:
        return units[-2], units[-1]
    if anchor not in units[1:]:
        raise InvalidPeriodError(
            f"所选自然{noun}不完整，或它的前一个自然{noun}不完整",
            details={"anchor": anchor, "available": list(units[1:])},
        )
    idx = units.index(anchor)
    return units[idx - 1], anchor


def resolve_preset(
    preset: PeriodPreset, options: PeriodOptions, *, anchor: str | None = None
) -> tuple[Period, Period]:
    """Resolve a preset into baseline A and comparison B."""
    first, last = options.coverage_start, options.coverage_end
    if first is None or last is None:
        raise InvalidPeriodError("数据集内没有有效发言，无法划分时段")
    if preset == PeriodPreset.HALVES:
        half = options.coverage_days // 2
        if half < 1:
            raise InvalidPeriodError("记录不足 2 个自然日，无法划分前后半期")
        a_end = first + timedelta(days=half - 1)
        return Period("前半期", first, a_end), Period("后半期", a_end + timedelta(days=1), last)
    if preset == PeriodPreset.ADJACENT_MONTHS:
        ma, mb = _pick_adjacent(options.complete_months, anchor, "月")
        return Period(ma, *_month_range(ma)), Period(mb, *_month_range(mb))
    if preset == PeriodPreset.ADJACENT_WEEKS:
        wa, wb = _pick_adjacent(options.complete_weeks, anchor, "周")
        a0, b0 = date.fromisoformat(wa), date.fromisoformat(wb)
        return (
            Period(f"{wa} 当周", a0, a0 + timedelta(days=6)),
            Period(f"{wb} 当周", b0, b0 + timedelta(days=6)),
        )
    raise InvalidPeriodError("自定义对比需要同时给出两期的开始与结束日期")
