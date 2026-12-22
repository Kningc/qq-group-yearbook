"""Application service orchestrating M3 Recap Studio: Plan CRUD, sync, freeze, & 4 exports."""

from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from typing import Any

from app.domain.ai_models import AI_TASK_VERSION
from app.domain.contracts import ShareSafeBundle
from app.domain.entities import Dataset, Group
from app.domain.enums import ImportStatus, SnapshotStatus
from app.domain.errors import AiContentError, DomainError, FrozenPlanError, NotFoundError
from app.domain.ids import DatasetId, GroupId, PlanId, SnapshotId
from app.domain.recap_models import (
    RecapAiContent,
    RecapModuleConfig,
    RecapPlan,
    RecapPrivacyOptions,
    ThemeManifest,
)
from app.recap.exporters.html import render_offline_html
from app.recap.exporters.poster import render_poster_png
from app.recap.exporters.zip_site import build_static_site_zip
from app.recap.freezer import (
    build_version_pins,
    compute_ai_artifact_version,
    freeze_plan_and_snapshot,
    verify_source_imports_removed,
)
from app.recap.planner import (
    apply_plan_updates,
    build_adaptive_modules,
    classify_period_adaptation,
    create_default_plan,
    merge_synced_modules,
)
from app.recap.redactor import ShareRedactorImpl
from app.recap.theme_registry import DEFAULT_THEME_REGISTRY
from app.services.events_media_service import EventsMediaService
from app.services.network_service import NetworkEvolutionService
from app.services.studio_snapshot_builder import (
    StudioMemberOption,
    StudioPreviewResult,
    build_fresh_snapshot_payload,
    editing_snapshot,
    plan_matches_dataset_scope,
    plan_needs_new_pins,
    refresh_snapshot_pins,
)
from app.services.workbench_service import WorkbenchService
from app.storage.repos.assets import SqliteAssetRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.members import SqliteMemberRepository
from app.storage.repos.pins import SqlitePinRepository
from app.storage.repos.recap import SqliteRecapRepository


def _now_ms() -> int:
    return int(time.time() * 1000)


class StudioService:
    """Protocol-agnostic M3 Recap Studio orchestration service."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        member_repo: SqliteMemberRepository,
        dataset_repo: SqliteDatasetRepository,
        asset_repo: SqliteAssetRepository,
        pin_repo: SqlitePinRepository,
        recap_repo: SqliteRecapRepository,
        workbench_service: WorkbenchService,
        network_service: NetworkEvolutionService,
        events_media_service: EventsMediaService,
    ) -> None:
        self._group_repo = group_repo
        self._member_repo = member_repo
        self._dataset_repo = dataset_repo
        self._asset_repo = asset_repo
        self._pin_repo = pin_repo
        self._recap_repo = recap_repo
        self._workbench = workbench_service
        self._network = network_service
        self._events = events_media_service
        self._redactor = ShareRedactorImpl()

    def list_themes(self) -> list[ThemeManifest]:
        return DEFAULT_THEME_REGISTRY.list_themes()

    def list_dataset_plans(self, dataset_id: DatasetId) -> list[RecapPlan]:
        if self._dataset_repo.get_dataset(dataset_id) is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        return [
            self._refresh_removed_flag(p)
            for p in self._recap_repo.list_plans_for_dataset(dataset_id)
        ]

    def list_group_plans(self, group_id: GroupId) -> list[RecapPlan]:
        if self._group_repo.get_group(group_id) is None:
            raise NotFoundError(f"Group not found: {group_id}")
        return [
            self._refresh_removed_flag(p) for p in self._recap_repo.list_plans_for_group(group_id)
        ]

    def get_plan(self, plan_id: PlanId, *, dataset_id: DatasetId | None = None) -> RecapPlan:
        plan = self._recap_repo.get_plan(plan_id)
        if plan is None:
            raise NotFoundError(f"Recap plan not found: {plan_id}")
        if dataset_id is not None and plan.dataset_id is not None and plan.dataset_id != dataset_id:
            raise NotFoundError(f"Recap plan {plan_id} does not belong to dataset {dataset_id}")
        return self._refresh_removed_flag(plan)

    def create_plan(
        self,
        dataset_id: DatasetId,
        *,
        title: str | None = None,
        subtitle: str | None = None,
        epilogue: str | None = None,
        theme_id: str = "yearbook",
        timezone: str | None = None,
        pinned_ids: Sequence[str] | None = None,
        privacy_options: RecapPrivacyOptions | None = None,
    ) -> RecapPlan:
        ds, group = self._require_dataset_and_group(dataset_id)
        eff_privacy = privacy_options or RecapPrivacyOptions()
        eff_tz = timezone or group.timezone

        all_pins = self._pin_repo.list_pins(dataset_id)
        eff_pinned_ids = (
            tuple(pinned_ids) if pinned_ids is not None else tuple(p.pin_id for p in all_pins[:6])
        )

        payload = build_fresh_snapshot_payload(
            ds=ds,
            group=group,
            timezone=eff_tz,
            interaction_scope=eff_privacy.interaction_scope,
            dataset_repo=self._dataset_repo,
            pin_repo=self._pin_repo,
            workbench=self._workbench,
            network=self._network,
            events=self._events,
        )
        filter_preset = {
            "interaction_scope": eff_privacy.interaction_scope.value,
            **ds.filter_preset_json,
        }
        pins = build_version_pins(
            group=group,
            dataset=ds,
            timezone=eff_tz,
            filter_preset=filter_preset,
            theme_id=theme_id,
            plan_version=1,
            ai_artifact_version="none",
        )
        now = _now_ms()
        snap_id = SnapshotId(f"snap_edit_{uuid.uuid4().hex[:12]}")
        self._recap_repo.save_snapshot(editing_snapshot(snap_id, ds, pins, payload, now))

        plan = create_default_plan(
            group_id=group.group_id,
            group_name=group.group_name,
            dataset_id=ds.dataset_id,
            snapshot_id=snap_id,
            snapshot_payload=payload,
            version_pins=pins,
            now_ms=now,
            title=title,
            subtitle=subtitle,
            epilogue=epilogue,
            theme_id=theme_id,
            pinned_ids=eff_pinned_ids,
            privacy_options=eff_privacy,
        )
        return self._recap_repo.save_plan(plan)

    def update_plan(
        self,
        plan_id: PlanId,
        *,
        dataset_id: DatasetId | None = None,
        title: str | None = None,
        subtitle: str | None = None,
        epilogue: str | None = None,
        theme_id: str | None = None,
        modules: Sequence[RecapModuleConfig] | None = None,
        pinned_ids: Sequence[str] | None = None,
        privacy_options: RecapPrivacyOptions | None = None,
    ) -> RecapPlan:
        plan = self.get_plan(plan_id, dataset_id=dataset_id)
        updated = apply_plan_updates(
            plan,
            now_ms=_now_ms(),
            title=title,
            subtitle=subtitle,
            epilogue=epilogue,
            theme_id=theme_id,
            modules=modules,
            pinned_ids=pinned_ids,
            privacy_options=privacy_options,
        )
        ai_ver = compute_ai_artifact_version(updated.modules, updated.ai_content)
        updated = updated.model_copy(
            update={
                "version_pins": updated.version_pins.model_copy(
                    update={"ai_artifact_version": ai_ver}
                )
            }
        )

        # Keep editing snapshot & version_pins consistent when interaction_scope or pins change!
        scope_changed = (
            updated.privacy_options.interaction_scope != plan.privacy_options.interaction_scope
        )
        eff_ds_id = dataset_id or updated.dataset_id
        ds = self._dataset_repo.get_dataset(eff_ds_id) if eff_ds_id is not None else None
        new_pins = ds is not None and plan_needs_new_pins(updated, self._recap_repo)
        # Excerpts from an edited dataset need a full rebuild: statistics, quotes, sources agree.
        rescoped = new_pins and ds is not None and not plan_matches_dataset_scope(updated, ds)
        if eff_ds_id is not None and (scope_changed or rescoped):
            saved_first = self._recap_repo.save_plan(updated)
            return self.sync_plan(eff_ds_id, saved_first.plan_id)

        if new_pins and ds is not None:
            refresh_snapshot_pins(
                plan=updated,
                ds=ds,
                now_ms=_now_ms(),
                dataset_repo=self._dataset_repo,
                pin_repo=self._pin_repo,
                recap_repo=self._recap_repo,
            )
        return self._recap_repo.save_plan(updated)

    def delete_plan(self, plan_id: PlanId, *, dataset_id: DatasetId | None = None) -> bool:
        self.get_plan(plan_id, dataset_id=dataset_id)
        return self._recap_repo.delete_plan(plan_id)

    def sync_plan(self, dataset_id: DatasetId, plan_id: PlanId) -> RecapPlan:
        """Refresh an `editing` plan against the latest stats, lexicon, bot roster, & pins."""
        plan = self.get_plan(plan_id, dataset_id=dataset_id)
        if plan.status == SnapshotStatus.FROZEN:
            raise FrozenPlanError("已冻结报告锁定了 9 项版本指纹，不可同步刷新最新统计")

        ds, group = self._require_dataset_and_group(dataset_id)
        eff_tz = plan.version_pins.timezone or group.timezone
        payload = build_fresh_snapshot_payload(
            ds=ds,
            group=group,
            timezone=eff_tz,
            interaction_scope=plan.privacy_options.interaction_scope,
            dataset_repo=self._dataset_repo,
            pin_repo=self._pin_repo,
            workbench=self._workbench,
            network=self._network,
            events=self._events,
        )
        span_days = int(payload.get("span_calendar_days", 0))
        complete_months = len(payload.get("complete_months") or [])
        adaptation = classify_period_adaptation(
            span_days,
            complete_months,
            first_date=str(payload["first_date"]) if payload.get("first_date") else None,
            last_date=str(payload["last_date"]) if payload.get("last_date") else None,
        )
        fresh_modules = build_adaptive_modules(
            payload, adaptation, pinned_count=len(plan.pinned_ids)
        )
        merged_modules = merge_synced_modules(plan.modules, fresh_modules)
        # AI copy quotes the scope it was made from; it cannot follow the report to another one.
        pinned_scope = plan.version_pins.filter_preset.get("interaction_scope", "all")
        same = pinned_scope == plan.privacy_options.interaction_scope
        same = same and plan_matches_dataset_scope(plan, ds)
        ai_content = plan.ai_content if same else RecapAiContent()
        ai_ver = compute_ai_artifact_version(merged_modules, ai_content)

        next_ver = plan.plan_version + 1
        filter_preset = {
            "interaction_scope": plan.privacy_options.interaction_scope.value,
            **ds.filter_preset_json,
        }
        new_pins = build_version_pins(
            group=group,
            dataset=ds,
            timezone=eff_tz,
            filter_preset=filter_preset,
            theme_id=plan.theme_id,
            plan_version=next_ver,
            ai_artifact_version=ai_ver,
        )
        now = _now_ms()
        snap_id = plan.snapshot_id or SnapshotId(f"snap_edit_{uuid.uuid4().hex[:12]}")
        self._recap_repo.save_snapshot(editing_snapshot(snap_id, ds, new_pins, payload, now))

        synced = plan.model_copy(
            update={
                "snapshot_id": snap_id,
                "period_mode": adaptation.period_mode,
                "modules": merged_modules,
                "ai_content": ai_content,
                "version_pins": new_pins,
                "source_imports_removed": False,
                "plan_version": next_ver,
                "updated_at_ms": now,
            }
        )
        return self._recap_repo.save_plan(synced)

    def freeze_plan(self, dataset_id: DatasetId, plan_id: PlanId) -> RecapPlan:
        """Freeze an editing plan & Zstd AnalysisSnapshot, cleaning up the replaced draft snap."""
        plan = self.get_plan(plan_id, dataset_id=dataset_id)
        if plan.status == SnapshotStatus.FROZEN:
            raise FrozenPlanError("该回顾报告已处于冻结状态")
        if any(s.verified_version != AI_TASK_VERSION for s in plan.ai_content.sections):
            raise AiContentError("草稿里有按旧规则核验的 AI 文案，请重新放入或移出后再冻结")

        # Ensure snapshot & filter_preset match current interaction_scope before freezing
        pinned_scope = str(plan.version_pins.filter_preset.get("interaction_scope", "all"))
        if pinned_scope != plan.privacy_options.interaction_scope.value:
            plan = self.sync_plan(dataset_id, plan_id)

        old_snap_id = plan.snapshot_id
        if old_snap_id is None:
            raise DomainError("Plan has no associated snapshot to freeze")
        snap = self._recap_repo.get_snapshot(old_snap_id)
        if snap is None:
            raise NotFoundError(f"Snapshot not found: {old_snap_id}")

        frozen_plan, frozen_snap = freeze_plan_and_snapshot(plan, snap, now_ms=_now_ms())
        self._recap_repo.save_snapshot(frozen_snap)
        saved_plan = self._recap_repo.save_plan(frozen_plan)
        if old_snap_id != frozen_snap.snapshot_id:
            self._recap_repo.delete_snapshot(old_snap_id)
        return saved_plan

    def build_plan_preview(
        self,
        plan_id: PlanId,
        *,
        theme_id: str | None = None,
    ) -> StudioPreviewResult:
        """Build live-privacy-redacted SceneBundle for Studio preview or verification."""
        plan, bundle, mk_to_pid = self._build_redacted_bundle(plan_id, theme_id=theme_id)
        person_by_id = {str(p["personId"]): p for p in bundle.personal_bundles}
        options: list[StudioMemberOption] = []
        for mk, pid in mk_to_pid.items():
            p = person_by_id.get(pid)
            if p is None:
                continue
            options.append(
                StudioMemberOption(
                    member_key=mk,
                    person_id=pid,
                    display_name=str(p["displayName"]),
                    valid_message_count=int(p["validMessageCount"]),
                    behavior_code=str(p["behaviorCode"]) if p.get("behaviorCode") else None,
                )
            )
        options.sort(key=lambda o: (-o.valid_message_count, o.person_id))
        return StudioPreviewResult(plan=plan, bundle=bundle, member_options=options)

    def get_plan_network(self, plan_id: PlanId, *, layer: str = "merged") -> dict[str, Any]:
        """Return frozen/snapshot interaction network redacted with live privacy overrides."""
        plan = self.get_plan(plan_id)
        if plan.snapshot_id is None:
            raise NotFoundError(f"Plan {plan_id} has no persisted snapshot")
        snap = self._recap_repo.get_snapshot(plan.snapshot_id)
        if snap is None:
            raise NotFoundError(f"Snapshot not found: {plan.snapshot_id}")
        live_members = self._member_repo.list_members(plan.group_id)
        overrides = self._member_repo.list_privacy_overrides(plan.group_id)
        return self._redactor.redact_frozen_network(
            plan=plan,
            snapshot=snap,
            live_members=live_members,
            persisted_overrides=overrides,
            layer=layer,
        )

    def export_plan_html(
        self,
        plan_id: PlanId,
        *,
        theme_id: str | None = None,
    ) -> tuple[str, str]:
        plan, bundle, _ = self._build_redacted_bundle(plan_id, theme_id=theme_id)
        html_doc = render_offline_html(bundle)
        return f"recap_{plan.plan_id}_{bundle.theme_id}.html", html_doc

    def export_plan_zip(
        self,
        plan_id: PlanId,
        *,
        theme_id: str | None = None,
    ) -> tuple[str, bytes]:
        plan, bundle, _ = self._build_redacted_bundle(plan_id, theme_id=theme_id)
        zip_bytes = build_static_site_zip(bundle)
        return f"recap_{plan.plan_id}_{bundle.theme_id}_site.zip", zip_bytes

    def export_plan_poster(
        self,
        plan_id: PlanId,
        *,
        scope: str = "group",
        member_key: str | None = None,
        person_id: str | None = None,
        preset_id: str | None = None,
        theme_id: str | None = None,
    ) -> tuple[str, bytes]:
        plan, bundle, mk_to_pid = self._build_redacted_bundle(plan_id, theme_id=theme_id)
        eff_pid = person_id
        if scope == "personal":
            if member_key is not None:
                eff_pid = mk_to_pid.get(member_key)
                if eff_pid is None:
                    raise NotFoundError("指定成员已隐藏、未达标或当前计划未开启个人视角")
            elif eff_pid is not None:
                # Strictly verify explicit person_id exists and is not hidden!
                if not any(p.get("personId") == eff_pid for p in bundle.personal_bundles):
                    raise NotFoundError(f"指定成员个人视角已隐藏或不可用: {eff_pid}")
            elif bundle.personal_bundles:
                eff_pid = str(bundle.personal_bundles[0]["personId"])
        png_bytes = render_poster_png(
            bundle,
            scope=scope,
            person_id=eff_pid,
            preset_id=preset_id,
        )
        suffix = f"personal_{eff_pid}" if (scope == "personal" and eff_pid) else "group"
        return f"poster_{plan.plan_id}_{bundle.theme_id}_{suffix}.png", png_bytes

    def _require_dataset_and_group(self, dataset_id: DatasetId) -> tuple[Dataset, Group]:
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group_for_imports(ds.group_id, ds.import_ids)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")
        return ds, group

    def _refresh_removed_flag(self, plan: RecapPlan) -> RecapPlan:
        live_imports = {
            str(imp.import_id)
            for imp in self._group_repo.list_imports(plan.group_id)
            if imp.status == ImportStatus.COMMITTED
        }
        removed = verify_source_imports_removed(
            plan.version_pins, live_imports, stored_flag=plan.source_imports_removed
        )
        if removed == plan.source_imports_removed:
            return plan
        return plan.model_copy(update={"source_imports_removed": removed})

    def _build_redacted_bundle(
        self,
        plan_id: PlanId,
        *,
        theme_id: str | None = None,
    ) -> tuple[RecapPlan, ShareSafeBundle, dict[str, str]]:
        plan = self.get_plan(plan_id)
        if theme_id is not None:
            DEFAULT_THEME_REGISTRY.get_theme(theme_id)
        if plan.snapshot_id is None:
            raise NotFoundError(f"Plan {plan_id} has no persisted snapshot")
        snap = self._recap_repo.get_snapshot(plan.snapshot_id)
        if snap is None:
            raise NotFoundError(f"Snapshot not found: {plan.snapshot_id}")

        live_members = self._member_repo.list_members(plan.group_id)
        overrides = self._member_repo.list_privacy_overrides(plan.group_id)

        bundle, mk_to_pid = self._redactor.build_studio_bundle(
            plan=plan,
            snapshot=snap,
            live_members=live_members,
            persisted_overrides=overrides,
            asset_resolver=lambda md5: self._asset_repo.resolve_local_path(plan.group_id, md5),
            theme_id_override=theme_id,
            source_imports_removed=plan.source_imports_removed,
        )
        return plan, bundle, mk_to_pid
