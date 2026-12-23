"""Turns a stored or unsaved plan into what the Studio shows and exports."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.domain.contracts import ShareSafeBundle
from app.domain.entities import Dataset
from app.domain.enums import SnapshotStatus
from app.domain.errors import NotFoundError
from app.domain.recap_models import RecapPlan, StoredSnapshotRecord
from app.recap.ai_words import shown_payload
from app.recap.choices import CardChoices, group_choices, personal_choices
from app.recap.pools import personal_page_members
from app.recap.privacy_guard import LivePrivacyContext, build_live_privacy_context
from app.recap.redactor import ShareRedactorImpl
from app.recap.theme_registry import DEFAULT_THEME_REGISTRY
from app.services.studio_snapshot_builder import StudioMemberOption, StudioPreviewResult
from app.storage.repos.assets import SqliteAssetRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.members import SqliteMemberRepository
from app.storage.repos.recap import SqliteRecapRepository

#: AI words of a dataset's pages, by kind and target.
ReportNotes = Callable[[Dataset], dict[str, dict[str, Any]]]


class StudioBundleBuilder:
    """Applies the current privacy rules to a plan's snapshot. Stores nothing."""

    def __init__(
        self,
        *,
        member_repo: SqliteMemberRepository,
        asset_repo: SqliteAssetRepository,
        recap_repo: SqliteRecapRepository,
        dataset_repo: SqliteDatasetRepository,
        ai_notes: ReportNotes,
    ) -> None:
        self._member_repo = member_repo
        self._asset_repo = asset_repo
        self._recap_repo = recap_repo
        self._dataset_repo = dataset_repo
        self._ai_notes = ai_notes
        self._redactor = ShareRedactorImpl()

    def snapshot_of(self, plan: RecapPlan) -> StoredSnapshotRecord:
        if plan.snapshot_id is None:
            raise NotFoundError(f"Plan {plan.plan_id} has no persisted snapshot")
        snap = self._recap_repo.get_snapshot(plan.snapshot_id)
        if snap is None:
            raise NotFoundError(f"Snapshot not found: {plan.snapshot_id}")
        if plan.status == SnapshotStatus.FROZEN or plan.dataset_id is None:
            return snap
        # A draft always shows the words the pages show now; freezing stores them.
        ds = self._dataset_repo.get_dataset(plan.dataset_id)
        notes = self._ai_notes(ds) if ds is not None else {}
        return snap.model_copy(update={"payload": {**snap.payload, "ai_notes": notes}})

    def build(
        self,
        plan: RecapPlan,
        *,
        theme_id: str | None = None,
        snapshot: StoredSnapshotRecord | None = None,
    ) -> tuple[ShareSafeBundle, dict[str, str]]:
        if theme_id is not None:
            DEFAULT_THEME_REGISTRY.get_theme(theme_id)
        return self._redactor.build_studio_bundle(
            plan=plan,
            snapshot=snapshot or self.snapshot_of(plan),
            live_members=self._member_repo.list_members(plan.group_id),
            persisted_overrides=self._member_repo.list_privacy_overrides(plan.group_id),
            asset_resolver=lambda md5: self._asset_repo.resolve_local_path(plan.group_id, md5),
            theme_id_override=theme_id,
            source_imports_removed=plan.source_imports_removed,
        )

    def preview(
        self,
        plan: RecapPlan,
        *,
        theme_id: str | None = None,
        snapshot: StoredSnapshotRecord | None = None,
    ) -> StudioPreviewResult:
        """The bundle plus the member selector, which stays outside of it."""
        bundle, mk_to_pid = self.build(plan, theme_id=theme_id, snapshot=snapshot)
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

    def choices(self, plan: RecapPlan, member_key: str | None = None) -> list[CardChoices]:
        """Candidates for the whole group, or for one member's page."""
        payload = shown_payload(plan, self.snapshot_of(plan).payload)
        ctx = self._privacy(plan, payload)
        if member_key is None:
            return group_choices(plan, payload, ctx)
        enabled = plan.privacy_options.enable_personal_views
        if member_key not in personal_page_members(payload, ctx, enabled=enabled):
            raise NotFoundError("这位成员没有个人回顾：可能已隐藏，或者没有开启个人回顾")
        return personal_choices(payload, ctx, member_key)

    def network(self, plan: RecapPlan, *, layer: str) -> dict[str, Any]:
        return self._redactor.redact_frozen_network(
            plan=plan,
            snapshot=self.snapshot_of(plan),
            live_members=self._member_repo.list_members(plan.group_id),
            persisted_overrides=self._member_repo.list_privacy_overrides(plan.group_id),
            layer=layer,
        )

    def _privacy(self, plan: RecapPlan, payload: dict[str, Any]) -> LivePrivacyContext:
        return build_live_privacy_context(
            group_id=plan.group_id,
            snapshot_member_dir=payload.get("member_directory") or {},
            live_members=self._member_repo.list_members(plan.group_id),
            persisted_overrides=self._member_repo.list_privacy_overrides(plan.group_id),
            anonymous_mode=plan.privacy_options.anonymous_mode,
        )
