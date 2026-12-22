"""Workbench application service: L1 metrics, three-tier search, governance, and HTML preview."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.contracts import ShareSafeBundle
from app.domain.entities import Dataset
from app.domain.enums import ComputeStatus, DisplayMode, InteractionScope
from app.domain.errors import NotFoundError
from app.domain.ids import DatasetId, GroupId, MemberKey, MsgId
from app.governance.identity import IdentityPresenter
from app.measure.context import MeasureFilter
from app.measure.dag import EvaluatedMetric, MeasureEngine
from app.recap.exporters.html import render_offline_html
from app.recap.redactor import ShareRedactorImpl
from app.services.dataset_presenter import present_member, present_messages
from app.services.models import PresentedMember, PresentedMessage
from app.storage.cache import SqliteMetricCache
from app.storage.repos.assets import SqliteAssetRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.history import SqliteHistoryRepository
from app.storage.repos.lexicon import SqliteLexiconRepository
from app.storage.repos.members import SqliteMemberRepository
from app.storage.search import SearchFilter, SqliteSearchEngine


@dataclass(frozen=True)
class PresentedSearchResult:
    dataset_id: str
    total: int
    elapsed_ms: float
    query_plan: list[dict[str, str]]
    items: list[PresentedMessage]


@dataclass(frozen=True)
class PresentedContextWindow:
    dataset_id: str
    target_msg_id: str
    target_index: int
    items: list[PresentedMessage]


def clamp_dataset_window(dataset: Dataset, filters: MeasureFilter) -> Dataset:
    """Intersect runtime filter start/end timestamps onto Dataset for strict cross-window SQL."""
    start = dataset.start_ts_ms
    end = dataset.end_ts_ms
    if filters.start_ts_ms is not None:
        start = filters.start_ts_ms if start is None else max(start, filters.start_ts_ms)
    if filters.end_ts_ms is not None:
        end = filters.end_ts_ms if end is None else min(end, filters.end_ts_ms)
    if start == dataset.start_ts_ms and end == dataset.end_ts_ms:
        return dataset
    return dataset.model_copy(update={"start_ts_ms": start, "end_ts_ms": end})


class WorkbenchService:
    """Protocol-agnostic orchestration for metrics, search, governance, and offline preview."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        member_repo: SqliteMemberRepository,
        dataset_repo: SqliteDatasetRepository,
        asset_repo: SqliteAssetRepository,
        search_engine: SqliteSearchEngine,
        measure_engine: MeasureEngine,
        metric_cache: SqliteMetricCache,
        history_repo: SqliteHistoryRepository,
        lexicon_repo: SqliteLexiconRepository | None = None,
    ) -> None:
        self._group_repo = group_repo
        self._member_repo = member_repo
        self._dataset_repo = dataset_repo
        self._asset_repo = asset_repo
        self._search_engine = search_engine
        self._measure_engine = measure_engine
        self._metric_cache = metric_cache
        self._history_repo = history_repo
        self._lexicon_repo = lexicon_repo
        self._redactor = ShareRedactorImpl()

    def evaluate_metrics(
        self,
        dataset_id: DatasetId,
        *,
        domain: str | None = None,
        metric_ids: list[str] | None = None,
        filters: MeasureFilter | None = None,
        include_local_assets: bool = True,
        use_cache: bool = True,
    ) -> tuple[dict[str, EvaluatedMetric], dict[str, PresentedMember]]:
        """Evaluate requested L1 metrics and return alongside safe member display-name map."""
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group_for_imports(ds.group_id, ds.import_ids)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")

        eff_filters = filters or MeasureFilter(timezone=group.timezone)
        clamped = clamp_dataset_window(ds, eff_filters)
        view = self._dataset_repo.open_view_for_dataset(clamped)

        # Gather import-level provenance & conflict diagnostics for group.overview / qa.diagnostics
        imports = [
            imp
            for imp in self._group_repo.list_imports(ds.group_id)
            if imp.import_id in ds.import_ids
        ]
        # Live count among the SELECTED imports only: the count stored at import time compares
        # against whatever was already in the group and would break single-import isolation.
        conflict_total = self._history_repo.count_conflicting_messages(ds)
        export_prov = [
            {
                "import_id": str(imp.import_id),
                "source_label": imp.source_label,
                "export_time_ms": imp.export_time_ms,
                "export_time_source": imp.export_time_source.value,
                "export_time_confidence": imp.export_time_confidence.value,
            }
            for imp in imports
        ]

        active_lexicon = (
            tuple(self._lexicon_repo.list_rules(ds.group_id, active_only=True))
            if self._lexicon_repo is not None
            else ()
        )
        evaluated = self._measure_engine.evaluate(
            view,
            group,
            domain=domain,
            metric_ids=metric_ids,
            filters=eff_filters,
            asset_resolver=self._asset_repo if include_local_assets else None,
            import_diagnostics={
                "conflict_count": conflict_total,
                "export_provenance": export_prov,
            },
            lexicon_rules=active_lexicon,
            use_cache=use_cache,
        )

        members = view.list_members()
        presenter = IdentityPresenter(members)
        member_map = {
            str(m.member_key): present_member(m, presenter, DisplayMode.WORKBENCH) for m in members
        }
        return evaluated, member_map

    def evaluate_domain_metrics(
        self,
        dataset_id: DatasetId,
        *,
        domain: str | None = None,
        metric_ids: list[str] | None = None,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        member_keys: list[str] | None = None,
        elem_types: list[str] | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        timezone: str | None = None,
        include_local_assets: bool = True,
        use_cache: bool = True,
    ) -> tuple[dict[str, EvaluatedMetric], dict[str, PresentedMember]]:
        """API-friendly metric evaluation wrapper keeping HTTP layer decoupled from measure/."""
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group(ds.group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")
        eff_filter = MeasureFilter(
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            member_keys=tuple(MemberKey(m) for m in (member_keys or [])),
            elem_types=tuple(elem_types or []),
            interaction_scope=interaction_scope,
            timezone=timezone or group.timezone,
        )
        return self.evaluate_metrics(
            dataset_id,
            domain=None if domain in (None, "all") else domain,
            metric_ids=metric_ids,
            filters=eff_filter,
            include_local_assets=include_local_assets,
            use_cache=use_cache,
        )

    def search_dataset(
        self,
        dataset_id: DatasetId,
        *,
        query: str = "",
        member_keys: list[str] | None = None,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        elem_types: list[str] | None = None,
        has_image: bool | None = None,
        has_reply: bool | None = None,
        has_file: bool | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        include_invalid: bool = False,
        limit: int = 50,
        offset: int = 0,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedSearchResult:
        """API-friendly search wrapper keeping HTTP layer decoupled from storage/search.py."""
        return self.search_messages(
            dataset_id,
            SearchFilter(
                query=query,
                member_keys=tuple(MemberKey(m) for m in (member_keys or [])),
                start_ts_ms=start_ts_ms,
                end_ts_ms=end_ts_ms,
                elem_types=tuple(elem_types or []),
                has_image=has_image,
                has_reply=has_reply,
                has_file=has_file,
                interaction_scope=interaction_scope,
                include_invalid=include_invalid,
                limit=limit,
                offset=offset,
            ),
            mode=mode,
        )

    def search_messages(
        self,
        dataset_id: DatasetId,
        filters: SearchFilter,
        *,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedSearchResult:
        """Execute Per-Term three-tier search and render hits strictly via IdentityPresenter."""
        view = self._dataset_repo.open_view(dataset_id)
        members = view.list_members()
        confirmed_bots = {m.member_key for m in members if m.is_bot_confirmed}
        res = self._search_engine.search(
            view.dataset,
            filters,
            confirmed_bots=confirmed_bots,
        )
        presented = present_messages(view, res.messages, members=members, mode=mode)
        return PresentedSearchResult(
            dataset_id=str(dataset_id),
            total=res.total,
            elapsed_ms=round(res.elapsed_ms, 2),
            query_plan=[
                {"raw": t.raw, "normalized": t.normalized, "route": t.route.value}
                for t in res.query_plan
            ],
            items=presented,
        )

    def get_message_context(
        self,
        dataset_id: DatasetId,
        msg_id: MsgId,
        *,
        before: int = 10,
        after: int = 10,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedContextWindow:
        """Retrieve privacy-safe surrounding message context for drilldown drawers."""
        view = self._dataset_repo.open_view(dataset_id)
        ctx = self._search_engine.get_message_context(
            view.dataset, msg_id, before=before, after=after
        )
        if ctx is None:
            raise NotFoundError(f"Message not found in dataset {dataset_id}: {msg_id}")
        presented = present_messages(view, ctx.messages, mode=mode)
        return PresentedContextWindow(
            dataset_id=str(dataset_id),
            target_msg_id=str(msg_id),
            target_index=ctx.target_index,
            items=presented,
        )

    def confirm_bots(
        self,
        group_id: GroupId,
        confirmations: dict[MemberKey, bool],
    ) -> tuple[list[PresentedMember], int]:
        """Batch confirm/unconfirm bot members, bump bot_roster_version, and invalidate caches."""
        group = self._group_repo.get_group(group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {group_id}")
        for mk, is_confirmed in confirmations.items():
            self._member_repo.update_member_governance(group_id, mk, is_bot_confirmed=is_confirmed)
        invalidated = 0
        if confirmations:
            self._group_repo.bump_version(group_id, "bot_roster_version")
            invalidated = self._metric_cache.invalidate_for_bot_roster_change(group_id)
        members = self._member_repo.list_members(group_id)
        presenter = IdentityPresenter(members)
        return [present_member(m, presenter, DisplayMode.WORKBENCH) for m in members], invalidated

    def build_preview_bundle(
        self,
        dataset_id: DatasetId,
        *,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        timezone: str | None = None,
        theme_id: str = "yearbook",
    ) -> ShareSafeBundle:
        """Build a privacy-redacted quick preview SceneBundle (Class-A JSON metrics only)."""
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group_for_imports(ds.group_id, ds.import_ids)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")

        eff_tz = timezone or group.timezone
        evaluated, _ = self.evaluate_metrics(
            dataset_id,
            metric_ids=[
                "group.overview",
                "time.rhythm",
                "time.daily",
                "social.interactions",
                "emote.overview",
                "person.profiles",
            ],
            filters=MeasureFilter(interaction_scope=interaction_scope, timezone=eff_tz),
            include_local_assets=False,
        )
        view = self._dataset_repo.open_view(dataset_id)
        metric_results = {
            mid: ev.result
            for mid, ev in evaluated.items()
            if ev.compute_status == ComputeStatus.SUCCEEDED
        }
        return self._redactor.build_quick_preview_bundle(
            group_name=group.group_name,
            members=view.list_members(),
            metrics=metric_results,
            theme_id=theme_id,
            frozen=False,
        )

    def export_preview_html(
        self,
        dataset_id: DatasetId,
        *,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        timezone: str | None = None,
        theme_id: str = "yearbook",
    ) -> str:
        """Generate a standalone offline HTML preview document via ShareRedactor."""
        bundle = self.build_preview_bundle(
            dataset_id,
            interaction_scope=interaction_scope,
            timezone=timezone,
            theme_id=theme_id,
        )
        return render_offline_html(bundle)
