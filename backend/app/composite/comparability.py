"""Comparability diagnostics for periods and datasets (ADR-004 §6)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from app.composite.attribution import MIN_VALID_PER_PERIOD
from app.composite.period_profile import ScopeProfile
from app.composite.periods import Period

_ACTIVE_GAP = 0.20
_COVERAGE_GAP = 0.20
_SIZE_RATIO = 2.0
_SPAN_RATIO = 1.5


class CheckLevel(StrEnum):
    OK = "ok"
    INFO = "info"
    WARN = "warn"
    BLOCK = "block"


@dataclass(frozen=True)
class ComparabilityCheck:
    code: str
    label: str
    level: CheckLevel
    message: str
    value_a: str
    value_b: str


@dataclass(frozen=True)
class DatasetFacts:
    """Group-level facts of one dataset side used only for comparability checks."""

    group_id: str
    first_date: date | None
    last_date: date | None
    window_start: datetime | None
    window_end: datetime | None
    confirmed_bots: int
    unconfirmed_candidates: int
    field_coverage: dict[str, float | None]

    @property
    def span_days(self) -> int:
        if self.first_date is None or self.last_date is None:
            return 0
        return (self.last_date - self.first_date).days + 1

    @property
    def has_window(self) -> bool:
        return self.window_start is not None or self.window_end is not None

    @property
    def window_text(self) -> str:
        if not self.has_window:
            return "未设置"
        start, end = (
            t.strftime("%Y-%m-%d %H:%M") if t is not None else "不限"
            for t in (self.window_start, self.window_end)
        )
        return f"{start} 至 {end}"


def _window_check(fa: DatasetFacts, fb: DatasetFacts) -> ComparabilityCheck:
    """Compare the actual window bounds, not merely whether a window exists."""
    if (fa.window_start, fa.window_end) == (fb.window_start, fb.window_end):
        level = CheckLevel.OK
        message = "两侧时间窗相同" if fa.has_window else "两侧均未设置时间窗"
    else:
        level = CheckLevel.INFO
        message = "两侧时间窗范围不同" if fa.has_window and fb.has_window else "仅一侧设置了时间窗"
    return ComparabilityCheck(
        "FILTERS", "数据集时间窗", level, message, fa.window_text, fb.window_text
    )


def _pct(value: float | None) -> str:
    return "无数据" if value is None else f"{value * 100:.1f}%"


def _sample_checks(a: ScopeProfile, b: ScopeProfile) -> list[ComparabilityCheck]:
    checks = []
    low = min(a.valid_count, b.valid_count)
    if low == 0:
        level, msg = CheckLevel.BLOCK, "至少一侧没有有效发言，不能作变化解释"
    elif low < MIN_VALID_PER_PERIOD:
        level = CheckLevel.WARN
        msg = f"至少一侧不足 {MIN_VALID_PER_PERIOD} 条有效发言，不输出变化解释"
    else:
        level, msg = CheckLevel.OK, "两侧样本量均达到门槛"
    checks.append(
        ComparabilityCheck(
            "SAMPLE_SIZE", "样本量", level, msg, f"{a.valid_count} 条", f"{b.valid_count} 条"
        )
    )
    if a.valid_count == 0:
        checks.append(
            ComparabilityCheck(
                "BASE_ZERO",
                "基期为零",
                CheckLevel.WARN,
                "基期为 0，只报告绝对差值与日均差值，不计算百分比",
                "0",
                str(b.valid_count),
            )
        )
    return checks


def _active_day_check(
    a: ScopeProfile, b: ScopeProfile, days_a: int, days_b: int
) -> ComparabilityCheck:
    ra = a.active_days / days_a if days_a else 0.0
    rb = b.active_days / days_b if days_b else 0.0
    gap = abs(ra - rb) >= _ACTIVE_GAP
    return ComparabilityCheck(
        "ACTIVE_DAYS",
        "活跃日",
        CheckLevel.INFO if gap else CheckLevel.OK,
        "活跃日占比差异较大，请同时查看活跃日日均" if gap else "活跃日占比接近",
        f"{a.active_days}/{days_a} 天",
        f"{b.active_days}/{days_b} 天",
    )


def _outside_days(p: Period, first: date | None, last: date | None) -> int:
    if first is None or last is None:
        return p.calendar_days
    inside = (min(p.end_date, last) - max(p.start_date, first)).days + 1
    return p.calendar_days - max(0, inside)


def check_periods(
    pa: Period,
    pb: Period,
    a: ScopeProfile,
    b: ScopeProfile,
    coverage_start: date | None,
    coverage_end: date | None,
) -> tuple[ComparabilityCheck, ...]:
    """Diagnostics for two periods of the same dataset."""
    da, db = pa.calendar_days, pb.calendar_days
    unequal = da != db
    checks = [
        ComparabilityCheck(
            "PERIOD_LENGTH",
            "自然日数",
            CheckLevel.WARN if unequal else CheckLevel.OK,
            "两期不等长，总量差值受天数影响，请以日均差值为准" if unequal else "两期等长",
            f"{da} 天",
            f"{db} 天",
        )
    ]
    overlap = (min(pa.end_date, pb.end_date) - max(pa.start_date, pb.start_date)).days + 1
    if overlap > 0:
        checks.append(
            ComparabilityCheck(
                "PERIOD_OVERLAP",
                "时段重叠",
                CheckLevel.WARN,
                f"两期重叠 {overlap} 天，重叠部分同时计入两侧",
                f"{pa.start_date} 至 {pa.end_date}",
                f"{pb.start_date} 至 {pb.end_date}",
            )
        )
    if pb.start_date < pa.start_date:
        checks.append(
            ComparabilityCheck(
                "PERIOD_ORDER",
                "时段先后",
                CheckLevel.INFO,
                "对比期早于基期，“新增”和“流失”按所选方向计算",
                str(pa.start_date),
                str(pb.start_date),
            )
        )
    out_a, out_b = (_outside_days(p, coverage_start, coverage_end) for p in (pa, pb))
    if out_a or out_b:
        checks.append(
            ComparabilityCheck(
                "PERIOD_COVERAGE",
                "记录覆盖",
                CheckLevel.WARN,
                "时段超出记录覆盖范围，超出的天数没有数据，会拉低自然日日均",
                f"超出 {out_a} 天",
                f"超出 {out_b} 天",
            )
        )
    checks.append(_active_day_check(a, b, da, db))
    checks.extend(_sample_checks(a, b))
    return tuple(checks)


def _far(x: float, y: float, ratio: float) -> bool:
    lo, hi = sorted((x, y))
    return hi > 0 and (lo == 0 or hi / lo >= ratio)


def overlap_days(fa: DatasetFacts, fb: DatasetFacts) -> int:
    if not (fa.first_date and fa.last_date and fb.first_date and fb.last_date):
        return 0
    start, end = max(fa.first_date, fb.first_date), min(fa.last_date, fb.last_date)
    return max(0, (end - start).days + 1)


_FIELD_LABELS = {
    "sender_uid": "发送者 UID",
    "group_card": "群名片",
    "nickname": "昵称",
    "image_md5": "图片 MD5",
}


def check_datasets(
    fa: DatasetFacts,
    fb: DatasetFacts,
    a: ScopeProfile,
    b: ScopeProfile,
    *,
    shared_messages: int | None,
) -> tuple[ComparabilityCheck, ...]:
    """Diagnostics for two independently aggregated datasets."""
    same_group = fa.group_id == fb.group_id
    size_far = _far(a.speaker_count, b.speaker_count, _SIZE_RATIO)
    span_far = _far(fa.span_days, fb.span_days, _SPAN_RATIO)
    common = overlap_days(fa, fb)
    checks = [
        ComparabilityCheck(
            "GROUP_RELATION",
            "群关系",
            CheckLevel.INFO,
            "两侧来自同一个群，仍只对比群级汇总；成员变化请用两时段对比"
            if same_group
            else "两侧来自不同的群，成员身份严格隔离，不匹配也不合并",
            "同群" if same_group else "群 A",
            "同群" if same_group else "群 B",
        ),
        ComparabilityCheck(
            "GROUP_SIZE",
            "发言人数",
            CheckLevel.WARN if size_far else CheckLevel.OK,
            "规模相差较大，请优先看人均与占比" if size_far else "规模接近",
            f"{a.speaker_count} 人",
            f"{b.speaker_count} 人",
        ),
        ComparabilityCheck(
            "SPAN",
            "自然日跨度",
            CheckLevel.WARN if span_far else CheckLevel.OK,
            "跨度相差较大，请以日均为准" if span_far else "跨度接近",
            f"{fa.span_days} 天",
            f"{fb.span_days} 天",
        ),
        ComparabilityCheck(
            "TIME_OVERLAP",
            "时间重叠",
            CheckLevel.OK if common else CheckLevel.WARN,
            f"两侧共同覆盖 {common} 天" if common else "两侧时间范围不重叠，差异可能来自不同时期",
            f"{fa.first_date} 至 {fa.last_date}" if fa.first_date else "无记录",
            f"{fb.first_date} 至 {fb.last_date}" if fb.first_date else "无记录",
        ),
        _window_check(fa, fb),
    ]
    one_sided = (fa.confirmed_bots == 0 and fa.unconfirmed_candidates > 0) != (
        fb.confirmed_bots == 0 and fb.unconfirmed_candidates > 0
    )
    checks.append(
        ComparabilityCheck(
            "BOT_ROSTER",
            "机器人名单",
            CheckLevel.WARN if one_sided else CheckLevel.OK,
            "一侧仍有未确认的机器人候选，“纯成员”口径不一致"
            if one_sided
            else "两侧机器人确认状态一致",
            f"已确认 {fa.confirmed_bots}，候选 {fa.unconfirmed_candidates}",
            f"已确认 {fb.confirmed_bots}，候选 {fb.unconfirmed_candidates}",
        )
    )
    checks.append(_active_day_check(a, b, fa.span_days, fb.span_days))
    for key, label in _FIELD_LABELS.items():
        ca, cb = fa.field_coverage.get(key), fb.field_coverage.get(key)
        far = ca is not None and cb is not None and abs(ca - cb) >= _COVERAGE_GAP
        checks.append(
            ComparabilityCheck(
                "FIELD_COVERAGE",
                f"字段覆盖 · {label}",
                CheckLevel.WARN if far else CheckLevel.OK,
                "覆盖率相差较大，相关指标可能不可比" if far else "覆盖率可比",
                _pct(ca),
                _pct(cb),
            )
        )
    if shared_messages:
        checks.append(
            ComparabilityCheck(
                "SHARED_MESSAGES",
                "共有消息",
                CheckLevel.WARN,
                f"两份数据集共有 {shared_messages} 条消息，两侧并非独立样本",
                f"{shared_messages} 条",
                f"{shared_messages} 条",
            )
        )
    checks.extend(_sample_checks(a, b))
    return tuple(checks)
