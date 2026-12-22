"""Multi-import history: merged datasets, conflict audits, export-time trust, observations."""

from __future__ import annotations

import itertools
import time
from collections import defaultdict
from collections.abc import Sequence

from app.domain.entities import Dataset, ImportRecord
from app.domain.enums import (
    ExportTimeSource,
    ImportStatus,
    MemberObservationField,
    TimeConfidence,
)
from app.domain.errors import (
    GroupMismatchError,
    InvalidExportTimeError,
    InvalidPeriodError,
    NotFoundError,
)
from app.domain.history import DeleteImpact, ExportTimeChange
from app.domain.ids import DatasetId, GroupId, ImportId, MemberKey
from app.governance.identity import IdentityPresenter
from app.services.dataset_presenter import select_members
from app.services.export_time_rules import (
    require_after_last_message,
    require_not_future,
    require_override,
)
from app.services.history_models import (
    DatasetHistory,
    MemberObservationTrack,
    ObservationHistory,
    ObservationPoint,
    ObservedTransition,
)
from app.services.quote_provenance import QuoteProvenanceAuditor
from app.storage.cache import SqliteMetricCache
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.export_time import SqliteExportTimeRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.history import SqliteHistoryRepository

OBSERVED_AT_DISCLAIMER = (
    "时间为导出时间（observed_at），只说明当时观测到的取值；不是真实授衔或改名日期。"
)


def _now_ms() -> int:
    return int(time.time() * 1000)


class HistoryService:
    """Protocol-agnostic orchestration for multi-import history (ADR-004 §2-§3)."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        dataset_repo: SqliteDatasetRepository,
        history_repo: SqliteHistoryRepository,
        export_time_repo: SqliteExportTimeRepository,
        metric_cache: SqliteMetricCache,
        quote_auditor: QuoteProvenanceAuditor,
    ) -> None:
        self._group_repo = group_repo
        self._dataset_repo = dataset_repo
        self._history_repo = history_repo
        self._export_time_repo = export_time_repo
        self._metric_cache = metric_cache
        self._quote_auditor = quote_auditor

    # ---- shared validation -------------------------------------------------------------

    def _dataset(self, dataset_id: DatasetId) -> Dataset:
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        return ds

    def _imports_of(self, dataset: Dataset) -> list[ImportRecord]:
        by_id = {i.import_id: i for i in self._group_repo.list_imports(dataset.group_id)}
        return [by_id[i] for i in dataset.import_ids if i in by_id]

    def validate_import_selection(
        self, group_id: GroupId, import_ids: Sequence[ImportId]
    ) -> tuple[ImportId, ...]:
        """Require at least one committed import, all from `group_id`; drop repeated ids."""
        if self._group_repo.get_group(group_id) is None:
            raise NotFoundError(f"Group not found: {group_id}")
        unique = tuple(dict.fromkeys(import_ids))
        if not unique:
            raise GroupMismatchError("数据集至少需要选择一份导入")
        for imp_id in unique:
            imp = self._group_repo.get_import(imp_id)
            if imp is None or imp.status != ImportStatus.COMMITTED:
                raise NotFoundError(f"Import not found: {imp_id}")
            if imp.group_id != group_id:
                raise GroupMismatchError(
                    "所选导入属于不同的群，禁止合并",
                    details={"import_id": str(imp_id), "expected_group_id": str(group_id)},
                )
        return unique

    # ---- datasets ----------------------------------------------------------------------

    def _history_for(self, dataset: Dataset) -> DatasetHistory:
        return DatasetHistory(
            dataset=dataset,
            counts=self._dataset_repo.open_view_for_dataset(dataset).get_counts(),
            breakdown=self._history_repo.merge_breakdown(dataset),
            imports=self._imports_of(dataset),
            conflict_message_count=self._history_repo.count_conflicting_messages(dataset),
        )

    def preview_merge(
        self,
        group_id: GroupId,
        import_ids: Sequence[ImportId],
        *,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
    ) -> DatasetHistory:
        """Six-layer funnel & overlap for a prospective selection without persisting anything."""
        selected = self.validate_import_selection(group_id, import_ids)
        return self._history_for(
            Dataset(
                dataset_id=DatasetId("preview"),
                group_id=group_id,
                name="preview",
                import_ids=selected,
                start_ts_ms=start_ts_ms,
                end_ts_ms=end_ts_ms,
                created_at_ms=0,
            )
        )

    def get_history(self, dataset_id: DatasetId) -> DatasetHistory:
        return self._history_for(self._dataset(dataset_id))

    def update_dataset(
        self,
        dataset_id: DatasetId,
        *,
        name: str | None = None,
        import_ids: Sequence[ImportId] | None = None,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        clear_window: bool = False,
    ) -> Dataset:
        """Edit name, import selection, or time window; caches of the group are invalidated."""
        ds = self._dataset(dataset_id)
        changes: dict[str, object] = {}
        if name is not None:
            if not name.strip():
                raise InvalidPeriodError("数据集名称不能为空")
            changes["name"] = name.strip()
        if import_ids is not None:
            changes["import_ids"] = self.validate_import_selection(ds.group_id, import_ids)
        if clear_window:
            changes.update(start_ts_ms=None, end_ts_ms=None)
        if start_ts_ms is not None:
            changes["start_ts_ms"] = start_ts_ms
        if end_ts_ms is not None:
            changes["end_ts_ms"] = end_ts_ms
        updated = ds.model_copy(update=changes)
        if (
            updated.start_ts_ms is not None
            and updated.end_ts_ms is not None
            and updated.start_ts_ms > updated.end_ts_ms
        ):
            raise InvalidPeriodError("数据集开始时间不能晚于结束时间")
        saved = self._dataset_repo.update_dataset(updated)
        self._metric_cache.invalidate_for_group_import_change(ds.group_id)
        return saved

    def get_delete_impact(self, import_id: ImportId) -> DeleteImpact:
        imp = self._group_repo.get_import(import_id)
        if imp is None:
            raise NotFoundError(f"Import not found: {import_id}")
        audit = self._quote_auditor.audit(imp.group_id, import_id)
        return self._history_repo.delete_impact(
            imp.group_id,
            import_id,
            quoting_plan_ids=audit.affected,
            uncertain_plan_ids=audit.uncertain,
        )

    # ---- export time -------------------------------------------------------------------

    def confirm_export_time(
        self,
        import_id: ImportId,
        *,
        export_time_ms: int | None = None,
        override_declared: bool = False,
        revert: bool = False,
    ) -> ExportTimeChange:
        """Promote/correct an export time to `user_confirmed (high)`, or restore the original."""
        imp = self._group_repo.get_import(import_id)
        if imp is None or imp.status != ImportStatus.COMMITTED:
            raise NotFoundError(f"Import not found: {import_id}")

        if revert:
            if imp.original_export_time_source is None:
                raise InvalidExportTimeError("该导入没有可恢复的原始导出时间")
            change = self._export_time_repo.apply(
                import_id,
                export_time_ms=imp.original_export_time_ms,
                source=imp.original_export_time_source,
                confidence=imp.original_export_time_confidence or TimeConfidence.UNKNOWN,
                confirmed_at_ms=None,
            )
        else:
            require_override(imp.export_time_source, override_declared=override_declared)
            new_ms = export_time_ms if export_time_ms is not None else imp.export_time_ms
            if new_ms is None:
                raise InvalidExportTimeError("该导入没有可接受的推断时间，请填写导出时间")
            require_after_last_message(new_ms, self._export_time_repo.last_message_ts(import_id))
            require_not_future(new_ms, _now_ms())
            change = self._export_time_repo.apply(
                import_id,
                export_time_ms=new_ms,
                source=ExportTimeSource.USER_CONFIRMED,
                confidence=TimeConfidence.HIGH,
                confirmed_at_ms=_now_ms(),
            )
        self._metric_cache.invalidate_for_group_import_change(imp.group_id)
        return change

    # ---- card / nickname / title observations ------------------------------------------

    def get_observation_history(
        self, dataset_id: DatasetId, *, only_differences: bool = False
    ) -> ObservationHistory:
        """Ordered trajectory when all export times are trusted, else unordered snapshots."""
        ds = self._dataset(dataset_id)
        imports = self._imports_of(ds)
        times = [i.export_time_ms for i in imports]
        untrusted = [
            i
            for i in imports
            if i.export_time_confidence != TimeConfidence.HIGH or i.export_time_ms is None
        ]
        reason: str | None = None
        if len(imports) < 2:
            mode = "single_import"
            reason = "仅选择了 1 份导入，没有可比较的跨导出观测"
        elif untrusted:
            mode = "unordered_snapshots"
            reason = f"{len(untrusted)} 份导入的导出时间不是高可信，无法确定先后"
        elif len(set(times)) != len(times):
            mode = "unordered_snapshots"
            reason = "存在导出时间完全相同的导入，无法确定先后"
        else:
            mode = "ordered"
            imports = sorted(imports, key=lambda i: i.export_time_ms or 0)

        view = self._dataset_repo.open_view_for_dataset(ds)
        members = view.list_members()
        presenter = IdentityPresenter(members)
        values, present = self._history_repo.list_observed_values(ds.group_id, ds.import_ids)
        table: dict[tuple[MemberKey, MemberObservationField], dict[ImportId, list[str]]] = (
            defaultdict(dict)
        )
        for v in values:
            table[(v.member_key, v.field_type)].setdefault(v.import_id, []).append(v.value)

        seq = {m.member_key: m.member_seq for m in members}
        tracks: list[MemberObservationTrack] = []
        for mk, field_type in sorted(table, key=lambda k: (seq.get(k[0], 0), k[0], k[1].value)):
            by_import = table[(mk, field_type)]
            points = [
                self._observation_point(imp, by_import.get(imp.import_id, []), mk, present)
                for imp in imports
            ]
            spoke = [p for p in points if p.status != "member_not_in_export"]
            has_diff = len({tuple(p.values) for p in spoke}) > 1
            if only_differences and not has_diff:
                continue
            tracks.append(
                MemberObservationTrack(
                    member_key=str(mk),
                    display_name=presenter.resolve(mk),
                    field_type=field_type,
                    has_difference=has_diff,
                    points=points,
                    transitions=self._transitions(spoke) if mode == "ordered" else [],
                )
            )
        shown = {t.member_key for t in tracks}
        return ObservationHistory(
            dataset_id=str(dataset_id),
            mode=mode,
            downgrade_reason=reason,
            disclaimer=OBSERVED_AT_DISCLAIMER,
            imports=imports,
            tracks=tracks,
            members=select_members(members, presenter, shown),
        )

    @staticmethod
    def _observation_point(
        imp: ImportRecord,
        values: list[str],
        member_key: MemberKey,
        present: dict[ImportId, set[MemberKey]],
    ) -> ObservationPoint:
        if values:
            status = "observed"
        elif member_key in present.get(imp.import_id, set()):
            status = "absent_in_export"
        else:
            status = "member_not_in_export"
        return ObservationPoint(
            import_id=str(imp.import_id),
            source_label=imp.source_label,
            observed_at_ms=imp.export_time_ms,
            observed_time_source=imp.export_time_source,
            observed_time_confidence=imp.export_time_confidence,
            status=status,
            values=values,
        )

    @staticmethod
    def _transitions(points: list[ObservationPoint]) -> list[ObservedTransition]:
        """Adjacent trusted observations whose value sets differ (missing fields never count)."""
        observed = [p for p in points if p.status == "observed"]
        return [
            ObservedTransition(
                from_import_id=a.import_id,
                to_import_id=b.import_id,
                from_observed_at_ms=a.observed_at_ms or 0,
                to_observed_at_ms=b.observed_at_ms or 0,
                from_values=a.values,
                to_values=b.values,
            )
            for a, b in itertools.pairwise(observed)
            if a.values != b.values
        ]
