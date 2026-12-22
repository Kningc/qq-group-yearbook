"""Recap Studio Planner: period-adaptive templates, availability omission, & Plan mutations."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.enums import AvailabilityStatus, SnapshotStatus
from app.domain.errors import DomainError, FrozenPlanError
from app.domain.ids import DatasetId, GroupId, PlanId, SnapshotId
from app.domain.recap_models import (
    RecapModuleConfig,
    RecapPlan,
    RecapPrivacyOptions,
    RecapVersionPins,
)
from app.recap.theme_registry import DEFAULT_THEME_REGISTRY

_OMIT_STATUSES: frozenset[AvailabilityStatus] = frozenset(
    {
        AvailabilityStatus.MISSING_FIELD,
        AvailabilityStatus.INSUFFICIENT_SAMPLE,
        AvailabilityStatus.NOT_APPLICABLE,
    }
)


@dataclass(frozen=True)
class PeriodAdaptation:
    """Result of automatic period adaptation based on calendar span & complete months."""

    period_mode: str
    period_badge: str
    default_subtitle: str
    reason: str
    supports_annual_comparison: bool


def classify_period_adaptation(
    span_calendar_days: int,
    complete_months: int,
    *,
    first_date: str | None = None,
    last_date: str | None = None,
) -> PeriodAdaptation:
    """Adapt recap structure automatically to dataset calendar span & full-month coverage.

    Examples:
    - 100-day sample (4 touched months, 2 complete months) -> `stage` (阶段/季度回顾),
      automatically omitting cross-year & year-over-year modules.
    - >=300 days & >=10 complete months -> `annual` (年度回顾).
    """
    date_span = f"{first_date} 至 {last_date}" if (first_date and last_date) else "当前分析区间"
    if span_calendar_days >= 300 and complete_months >= 10:
        return PeriodAdaptation(
            period_mode="annual",
            period_badge="年度回顾",
            default_subtitle=f"{date_span} · 共 {span_calendar_days} 个自然日年度志",
            reason=(
                f"覆盖 {span_calendar_days} 自然日且含 {complete_months} 个完整自然月，"
                "启用年度回顾模板"
            ),
            supports_annual_comparison=True,
        )
    if span_calendar_days >= 75:
        return PeriodAdaptation(
            period_mode="stage",
            period_badge="阶段 / 季度回顾",
            default_subtitle=f"{date_span} · {span_calendar_days} 天阶段纪实",
            reason=(
                f"覆盖 {span_calendar_days} 个自然日（完整自然月 {complete_months} 个），"
                "自动采用阶段/季度回顾形态并省略跨年与年度同比板块"
            ),
            supports_annual_comparison=False,
        )
    if span_calendar_days >= 25:
        return PeriodAdaptation(
            period_mode="monthly",
            period_badge="月度阶段回顾",
            default_subtitle=f"{date_span} · {span_calendar_days} 天群聊月志",
            reason=(
                f"覆盖 {span_calendar_days} 个自然日，"
                "自动采用月度阶段回顾形态并省略跨年与年度同比板块"
            ),
            supports_annual_comparison=False,
        )
    return PeriodAdaptation(
        period_mode="short",
        period_badge="短期精华回顾",
        default_subtitle=f"{date_span} · {span_calendar_days} 天精华片段",
        reason=(
            f"覆盖 {span_calendar_days} 个自然日，自动采用短期精华形态并省略跨年与长期分段板块"
        ),
        supports_annual_comparison=False,
    )


def _metric_availability(
    snapshot_payload: Mapping[str, Any], metric_id: str
) -> tuple[AvailabilityStatus, str | None]:
    metrics = snapshot_payload.get("metrics") or {}
    entry = metrics.get(metric_id)
    if not isinstance(entry, Mapping):
        return AvailabilityStatus.NOT_COMPUTED, "指标尚未计算"
    raw_avail = str(entry.get("availability", AvailabilityStatus.NOT_COMPUTED.value))
    try:
        avail = AvailabilityStatus(raw_avail)
    except ValueError:
        avail = AvailabilityStatus.NOT_COMPUTED
    reason = entry.get("diagnostic_reason")
    return avail, str(reason) if reason else None


def build_adaptive_modules(
    snapshot_payload: Mapping[str, Any],
    adaptation: PeriodAdaptation,
    *,
    pinned_count: int = 0,
) -> tuple[RecapModuleConfig, ...]:
    """Generate default ordered scene modules, auto-omitting unavailable/inapplicable chapters."""
    composite = snapshot_payload.get("composite") or {}
    events_avail_raw = str((composite.get("events") or {}).get("availability", "NOT_APPLICABLE"))
    hl_avail_raw = str((composite.get("highlights") or {}).get("availability", "NOT_APPLICABLE"))

    ov_avail, ov_reason = _metric_availability(snapshot_payload, "group.overview")
    rhythm_avail, rhythm_reason = _metric_availability(snapshot_payload, "time.rhythm")
    word_avail, word_reason = _metric_availability(snapshot_payload, "word.overview")
    meme_avail, meme_reason = _metric_availability(snapshot_payload, "meme.overview")
    emote_avail, emote_reason = _metric_availability(snapshot_payload, "emote.overview")
    social_avail, social_reason = _metric_availability(snapshot_payload, "social.interactions")
    rec_avail, rec_reason = _metric_availability(snapshot_payload, "rec.records")

    # Events/highlights are available if composite detected any OR user pinned items
    if (
        pinned_count > 0
        or events_avail_raw == AvailabilityStatus.OK.value
        or hl_avail_raw == AvailabilityStatus.OK.value
    ):
        hl_avail = AvailabilityStatus.OK
        hl_reason: str | None = None
    else:
        try:
            hl_avail = AvailabilityStatus(hl_avail_raw)
        except ValueError:
            hl_avail = AvailabilityStatus.INSUFFICIENT_SAMPLE
        hl_reason = "当前区间未检出高密度名场面且无人工钉选"

    annual_avail = (
        AvailabilityStatus.OK
        if adaptation.supports_annual_comparison
        else AvailabilityStatus.NOT_APPLICABLE
    )
    annual_reason = (
        None
        if adaptation.supports_annual_comparison
        else "非完整年度区间，自动省略跨年与年度同比板块"
    )

    specs: list[tuple[str, str, str, AvailabilityStatus, str | None]] = [
        ("group-overview", "核心总览", "六层计数漏斗、活跃人数与双口径日均", ov_avail, ov_reason),
        (
            "time-rhythm",
            "时间节奏",
            "24×7 作息热力图、逐日曲线、高峰与节奏分段",
            rhythm_avail,
            rhythm_reason,
        ),
        (
            "topics-words",
            "话题与热词兴衰",
            "高频热词、每千条提及率与话题波动",
            word_avail,
            word_reason,
        ),
        (
            "memes-repeats",
            "群梗与复读接龙",
            "多人接龙、短梗、数字梗与接龙风云榜",
            meme_avail,
            meme_reason,
        ),
        (
            "emotes-stickers",
            "表情与热门表情包墙",
            "四类表情总览与热门自定义贴纸墙",
            emote_avail,
            emote_reason,
        ),
        (
            "social-network",
            "互动网络与核心搭档",
            "明确互动分区、社群与双向高频搭档",
            social_avail,
            social_reason,
        ),
        (
            "events-highlights",
            "名场面与事件回放",
            "阶段高光时刻、钉选事件与记忆锚点",
            hl_avail,
            hl_reason,
        ),
        (
            "group-records",
            "群纪录与趣味榜单",
            "最忙日/分钟、最长发言、连图与破冰榜",
            rec_avail,
            rec_reason,
        ),
        (
            "annual-comparison",
            "跨年与年度同比",
            "全年十二月演进与跨年活跃度对比",
            annual_avail,
            annual_reason,
        ),
        ("epilogue", "回顾结语", "属于这段群聊记忆的收官寄语", AvailabilityStatus.OK, None),
    ]

    modules: list[RecapModuleConfig] = []
    for mod_id, title, subtitle, avail, reason in specs:
        omit = avail in _OMIT_STATUSES
        modules.append(
            RecapModuleConfig(
                id=mod_id,
                enabled=not omit,
                title=title,
                subtitle=subtitle,
                note="",
                ai_copy="",
                availability=avail,
                auto_omitted=omit,
                omit_reason=reason if omit else None,
            )
        )
    return tuple(modules)


def create_default_plan(
    *,
    group_id: GroupId,
    group_name: str,
    dataset_id: DatasetId,
    snapshot_id: SnapshotId,
    snapshot_payload: Mapping[str, Any],
    version_pins: RecapVersionPins,
    now_ms: int,
    title: str | None = None,
    subtitle: str | None = None,
    epilogue: str | None = None,
    theme_id: str = "yearbook",
    pinned_ids: Sequence[str] = (),
    privacy_options: RecapPrivacyOptions | None = None,
) -> RecapPlan:
    """Create a new period-adaptive editing RecapPlan bound to an initial snapshot."""
    DEFAULT_THEME_REGISTRY.get_theme(theme_id)
    span_days = int(snapshot_payload.get("span_calendar_days", 0))
    complete_months = len(snapshot_payload.get("complete_months") or [])
    first_date = snapshot_payload.get("first_date")
    last_date = snapshot_payload.get("last_date")

    adaptation = classify_period_adaptation(
        span_days,
        complete_months,
        first_date=str(first_date) if first_date else None,
        last_date=str(last_date) if last_date else None,
    )
    modules = build_adaptive_modules(snapshot_payload, adaptation, pinned_count=len(pinned_ids))

    plan_id = PlanId(f"plan_{uuid.uuid4().hex[:12]}")
    default_title = f"{group_name} · {adaptation.period_badge}"
    default_epilogue = (
        f"以上数据完全由本地离线记录统计生成，记录了 {group_name} 在这段时间里的共同回响。"
    )
    eff_privacy = privacy_options or RecapPrivacyOptions()
    pins = version_pins.model_copy(update={"theme_plan_version": f"{theme_id}@v1"})

    return RecapPlan(
        plan_id=plan_id,
        group_id=group_id,
        dataset_id=dataset_id,
        snapshot_id=snapshot_id,
        title=(title or "").strip() or default_title,
        subtitle=(subtitle if subtitle is not None else adaptation.default_subtitle).strip(),
        epilogue=(epilogue if epilogue is not None else default_epilogue).strip(),
        period_mode=adaptation.period_mode,
        theme_id=theme_id,
        status=SnapshotStatus.EDITING,
        modules=modules,
        pinned_ids=tuple(dict.fromkeys(str(p) for p in pinned_ids if str(p).strip())),
        privacy_options=eff_privacy,
        version_pins=pins,
        source_imports_removed=False,
        plan_version=1,
        created_at_ms=now_ms,
        updated_at_ms=now_ms,
        frozen_at_ms=None,
    )


def apply_plan_updates(
    plan: RecapPlan,
    *,
    now_ms: int,
    title: str | None = None,
    subtitle: str | None = None,
    epilogue: str | None = None,
    theme_id: str | None = None,
    modules: Sequence[RecapModuleConfig] | None = None,
    pinned_ids: Sequence[str] | None = None,
    privacy_options: RecapPrivacyOptions | None = None,
) -> RecapPlan:
    """Apply user edits to an `editing` plan; reject structural edits on `frozen` plans."""
    if plan.status == SnapshotStatus.FROZEN:
        raise FrozenPlanError(
            "已冻结报告不可修改统计结构或编排，请直接重导（将实时应用最新隐私规则）或新建编辑中报告"
        )

    next_theme = theme_id if theme_id is not None else plan.theme_id
    DEFAULT_THEME_REGISTRY.get_theme(next_theme)

    next_pinned_ids = (
        tuple(dict.fromkeys(str(p) for p in pinned_ids if str(p).strip()))
        if pinned_ids is not None
        else plan.pinned_ids
    )

    next_modules = plan.modules
    if modules is not None:
        seen_ids: set[str] = set()
        cleaned: list[RecapModuleConfig] = []
        existing_by_id = {m.id: m for m in plan.modules}
        for mod in modules:
            if mod.id in seen_ids:
                raise DomainError(f"Duplicate module id in plan update: {mod.id}")
            seen_ids.add(mod.id)
            prev = existing_by_id.get(mod.id)
            # Preserve backend-evaluated availability / auto-omit metadata when not supplied
            if prev is not None and prev.auto_omitted:
                if mod.id == "events-highlights" and next_pinned_ids:
                    cleaned.append(
                        mod.model_copy(
                            update={
                                "enabled": True,
                                "availability": AvailabilityStatus.OK,
                                "auto_omitted": False,
                                "omit_reason": None,
                            }
                        )
                    )
                else:
                    cleaned.append(
                        mod.model_copy(
                            update={
                                "enabled": False,
                                "availability": prev.availability,
                                "auto_omitted": True,
                                "omit_reason": prev.omit_reason,
                            }
                        )
                    )
            else:
                cleaned.append(mod)
        next_modules = tuple(cleaned)
    elif next_pinned_ids:
        # Adding first pin to a sparse plan un-omits & activates events-highlights automatically
        next_modules = tuple(
            m.model_copy(
                update={
                    "enabled": True,
                    "availability": AvailabilityStatus.OK,
                    "auto_omitted": False,
                    "omit_reason": None,
                }
            )
            if (m.id == "events-highlights" and m.auto_omitted)
            else m
            for m in next_modules
        )

    next_version = plan.plan_version + 1
    next_pins = plan.version_pins.model_copy(
        update={"theme_plan_version": f"{next_theme}@v{next_version}"}
    )

    return plan.model_copy(
        update={
            "title": (title.strip() if title is not None and title.strip() else plan.title),
            "subtitle": subtitle.strip() if subtitle is not None else plan.subtitle,
            "epilogue": epilogue.strip() if epilogue is not None else plan.epilogue,
            "theme_id": next_theme,
            "modules": next_modules,
            "pinned_ids": next_pinned_ids,
            "privacy_options": (
                privacy_options if privacy_options is not None else plan.privacy_options
            ),
            "version_pins": next_pins,
            "plan_version": next_version,
            "updated_at_ms": now_ms,
        }
    )


def merge_synced_modules(
    existing_modules: Sequence[RecapModuleConfig],
    fresh_modules: Sequence[RecapModuleConfig],
) -> tuple[RecapModuleConfig, ...]:
    """Re-sync editing modules against refreshed availability while keeping user edits & order."""
    fresh_by_id = {m.id: m for m in fresh_modules}
    merged: list[RecapModuleConfig] = []
    seen: set[str] = set()

    for old in existing_modules:
        fresh = fresh_by_id.get(old.id)
        if fresh is None:
            continue
        seen.add(old.id)
        if fresh.auto_omitted:
            next_enabled = False
        elif old.auto_omitted:
            # Previously system-omitted (not manually turned off by user) -> re-enable on recovery
            next_enabled = True
        else:
            next_enabled = old.enabled
        merged.append(
            old.model_copy(
                update={
                    "availability": fresh.availability,
                    "auto_omitted": fresh.auto_omitted,
                    "omit_reason": fresh.omit_reason,
                    "enabled": next_enabled,
                }
            )
        )

    for fresh in fresh_modules:
        if fresh.id not in seen:
            merged.append(fresh)

    return tuple(merged)
