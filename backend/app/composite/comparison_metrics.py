"""Side-by-side metric table, composition, and concentration for any two profiles (ADR-004)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.composite.period_profile import COMPOSITION_KEYS, ScopeProfile
from app.domain.enums import AvailabilityStatus


@dataclass(frozen=True)
class MetricDelta:
    """One compared metric; `pct_change` is null whenever the baseline is zero or undefined."""

    key: str
    label: str
    section: str
    unit: str  # "count" | "per_day" | "per_member" | "ratio" | "per_100"
    value_a: float | None
    value_b: float | None
    delta: float | None
    pct_change: float | None
    pct_reason: str | None  # "BASE_ZERO" | "NOT_APPLICABLE"
    availability: AvailabilityStatus


@dataclass(frozen=True)
class CompositionDelta:
    key: str
    label: str
    count_a: int
    count_b: int
    share_a: float | None
    share_b: float | None
    delta_share: float | None


@dataclass(frozen=True)
class Concentration:
    """Anonymous message-concentration statistics (no member identity)."""

    speaker_count: int
    top1_share: float | None
    top3_share: float | None
    top10_share: float | None
    members_for_80_pct: int | None
    pareto_member_share: float | None
    gini: float | None


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def compare_values(
    key: str, label: str, section: str, unit: str, a: float | None, b: float | None
) -> MetricDelta:
    """Apply the baseline-zero rule: no percentage unless the baseline is strictly positive."""
    if a is None or b is None:
        return MetricDelta(
            key, label, section, unit, a, b, None, None, "NOT_APPLICABLE",
            AvailabilityStatus.NOT_APPLICABLE,
        )  # fmt: skip
    has_base = a > 0
    return MetricDelta(
        key=key,
        label=label,
        section=section,
        unit=unit,
        value_a=a,
        value_b=b,
        delta=b - a,
        pct_change=(b - a) / a if has_base else None,
        pct_reason=None if has_base else "BASE_ZERO",
        availability=AvailabilityStatus.VALID_ZERO if a == b == 0 else AvailabilityStatus.OK,
    )


_Getter = Callable[[ScopeProfile, int], float | None]


def _summary(name: str) -> _Getter:
    # Structural graph ratios are undefined without at least two speakers.
    return lambda p, _d: float(p.network_summary[name]) if p.speaker_count >= 2 else None


_METRICS: tuple[tuple[str, str, str, str, _Getter], ...] = (
    ("valid_message_count", "有效发言", "volume", "count", lambda p, _d: p.valid_count),
    ("calendar_daily_avg", "自然日日均", "volume", "per_day",
     lambda p, d: _ratio(p.valid_count, d)),
    ("active_daily_avg", "活跃日日均", "volume", "per_day",
     lambda p, _d: _ratio(p.valid_count, p.active_days)),
    ("active_days", "活跃天数", "volume", "count", lambda p, _d: p.active_days),
    ("speaker_count", "发言人数", "volume", "count", lambda p, _d: p.speaker_count),
    ("per_capita", "人均发言", "volume", "per_member",
     lambda p, _d: _ratio(p.valid_count, p.speaker_count)),
    ("analyzable_text_message_count", "可分析文本", "volume", "count",
     lambda p, _d: p.analyzable_count),
    ("recalled_count", "撤回消息", "content", "count", lambda p, _d: p.recalled_count),
    ("recalled_share", "撤回占全部记录", "content", "ratio",
     lambda p, _d: _ratio(p.recalled_count, p.record_count)),
    ("photo_per_100", "图片", "media", "per_100",
     lambda p, _d: _ratio(p.photo_count * 100, p.valid_count)),
    ("sticker_per_100", "贴纸", "media", "per_100",
     lambda p, _d: _ratio(p.sticker_count * 100, p.valid_count)),
    ("face_per_100", "QQ 与商城表情", "media", "per_100",
     lambda p, _d: _ratio(p.face_count * 100, p.valid_count)),
    ("emoji_per_100", "Emoji", "media", "per_100",
     lambda p, _d: _ratio(p.emoji_count * 100, p.valid_count)),
    ("av_file_per_100", "语音视频文件", "media", "per_100",
     lambda p, _d: _ratio(p.av_file_count * 100, p.valid_count)),
    ("interaction_total", "明确互动", "network", "count", lambda p, _d: p.interaction_total),
    ("interaction_per_100", "互动密度", "network", "per_100",
     lambda p, _d: _ratio(p.interaction_total * 100, p.valid_count)),
    ("network_density", "网络密度", "network", "ratio", _summary("density")),
    ("reciprocity", "互惠度", "network", "ratio", _summary("reciprocity")),
    ("avg_clustering", "平均聚类系数", "network", "ratio", _summary("avg_clustering")),
)  # fmt: skip


def compare_metrics(
    a: ScopeProfile, b: ScopeProfile, days_a: int, days_b: int
) -> tuple[MetricDelta, ...]:
    return tuple(
        compare_values(key, label, section, unit, get(a, days_a), get(b, days_b))
        for key, label, section, unit, get in _METRICS
    )


def compare_composition(a: ScopeProfile, b: ScopeProfile) -> tuple[CompositionDelta, ...]:
    """Mutually exclusive buckets whose counts sum to valid messages on each side."""
    result = []
    for key, label in COMPOSITION_KEYS:
        ca, cb = a.composition[key], b.composition[key]
        sa, sb = _ratio(ca, a.valid_count), _ratio(cb, b.valid_count)
        result.append(
            CompositionDelta(
                key, label, ca, cb, sa, sb, sb - sa if sa is not None and sb is not None else None
            )
        )
    return tuple(result)


def compute_concentration(p: ScopeProfile) -> Concentration:
    counts = sorted(p.member_counts.values(), reverse=True)
    total, n = sum(counts), len(counts)
    if not total:
        return Concentration(0, None, None, None, None, None, None)
    running, needed = 0, 0
    for c in counts:
        running += c
        needed += 1
        if running * 5 >= total * 4:
            break
    ascending = counts[::-1]
    weighted = sum((2 * i - n - 1) * c for i, c in enumerate(ascending, start=1))
    return Concentration(
        speaker_count=n,
        top1_share=counts[0] / total,
        top3_share=sum(counts[:3]) / total,
        top10_share=sum(counts[:10]) / total,
        members_for_80_pct=needed,
        pareto_member_share=needed / n,
        gini=weighted / (n * total),
    )
