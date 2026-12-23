"""Import, dataset, and member governance orchestration service (protocol-agnostic)."""

from __future__ import annotations

import time
import uuid
from typing import Any

from app.domain.entities import (
    Dataset,
    Group,
    ImportRecord,
    JobRecord,
    LocalAsset,
    MalformedDiagnostic,
    ParsedRecord,
    SourceProbeResult,
)
from app.domain.enums import DisplayMode, ImportStatus
from app.domain.errors import DuplicateImportError, GroupMismatchError, NotFoundError
from app.domain.ids import DatasetId, GroupId, ImportId, JobId, MemberKey
from app.governance.identity import IdentityPresenter
from app.ingestion.adapter import QceSourceAdapter
from app.jobs.runner import JobRunner
from app.nlp.lexicon_rules import CompiledLexicon, compile_lexicon_rules
from app.services.dataset_presenter import (
    build_dataset_summary,
    list_presented_messages,
    present_member,
)
from app.services.dataset_window import require_window
from app.services.export_time_rules import (
    confirm_at_import,
    export_time_fields,
    import_priority_key,
    require_after_last_message,
)
from app.services.member_aggregator import (
    MemberAccumulator,
    accumulate_member,
    build_member_records,
    default_dataset_name,
)
from app.services.models import (
    DatasetSummary,
    ImportExecutionResult,
    PresentedMember,
    PresentedMessage,
)
from app.services.quote_provenance import QuoteProvenanceAuditor
from app.storage.cache import SqliteMetricCache
from app.storage.repos.assets import SqliteAssetRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.lexicon import SqliteLexiconRepository
from app.storage.repos.members import SqliteMemberRepository
from app.storage.repos.messages import SqliteMessageRepository

_BATCH_SIZE = 2000


def _now_ms() -> int:
    return int(time.time() * 1000)


class ImportService:
    """Orchestrates QCE imports, datasets, deletion rollback, and member governance."""

    def __init__(
        self,
        *,
        adapter: QceSourceAdapter,
        group_repo: SqliteGroupRepository,
        message_repo: SqliteMessageRepository,
        member_repo: SqliteMemberRepository,
        dataset_repo: SqliteDatasetRepository,
        asset_repo: SqliteAssetRepository,
        job_runner: JobRunner,
        quote_auditor: QuoteProvenanceAuditor,
        metric_cache: SqliteMetricCache | None = None,
        lexicon_repo: SqliteLexiconRepository | None = None,
    ) -> None:
        self._adapter = adapter
        self._group_repo = group_repo
        self._message_repo = message_repo
        self._member_repo = member_repo
        self._dataset_repo = dataset_repo
        self._asset_repo = asset_repo
        self._job_runner = job_runner
        self._quote_auditor = quote_auditor
        self._metric_cache = metric_cache
        self._lexicon_repo = lexicon_repo

    def probe_source(
        self,
        source_path: str,
        *,
        user_confirmed_export_time_ms: int | None = None,
    ) -> SourceProbeResult:
        return self._adapter.probe(
            source_path,
            user_confirmed_export_time_ms=user_confirmed_export_time_ms,
        )

    def import_source(
        self,
        source_path: str,
        *,
        user_confirmed_export_time_ms: int | None = None,
        override_declared: bool = False,
        allow_duplicate: bool = False,
        dataset_name: str | None = None,
        existing_job_id: JobId | None = None,
    ) -> ImportExecutionResult:
        """Execute two-phase streaming import with variant preservation and O(1) RAM bounds."""
        retry_params: dict[str, Any] = {
            "source_path": source_path,
            "user_confirmed_export_time_ms": user_confirmed_export_time_ms,
            "override_declared": override_declared,
            "allow_duplicate": allow_duplicate,
            "dataset_name": dataset_name,
        }
        # Probe without the user's time: what the source itself says stays recoverable.
        probe = self._adapter.probe(source_path)
        now = _now_ms()
        confirmed = confirm_at_import(
            probe.export_time,
            user_confirmed_export_time_ms,
            override_declared=override_declared,
            now_ms=now,
        )
        export_time = confirmed or probe.export_time
        group = self._group_repo.get_or_create_group(probe.peer_uid, probe.group_name, now)

        if not allow_duplicate:
            existing = self._group_repo.find_committed_by_manifest_hash(
                group.group_id, probe.manifest_hash
            )
            if existing is not None:
                raise DuplicateImportError(
                    f"Source with manifest hash {probe.manifest_hash[:12]} is already imported",
                    details={"existing_import_id": str(existing.import_id)},
                )

        import_id = ImportId(f"imp_{uuid.uuid4().hex[:12]}")
        if existing_job_id is not None:
            job = self._job_runner.start(
                existing_job_id,
                target_id=str(import_id),
                checkpoint={"stage": "staging", "retry_params": retry_params},
            )
        else:
            job = self._job_runner.create(
                "import",
                target_id=str(import_id),
                checkpoint={"stage": "created", "retry_params": retry_params},
            )
            self._job_runner.start(
                job.job_id,
                checkpoint={"stage": "staging", "retry_params": retry_params},
            )

        existing_committed = [
            imp
            for imp in self._group_repo.list_imports(group.group_id)
            if imp.status == ImportStatus.COMMITTED
        ]

        staging = self._group_repo.create_staging_import(
            ImportRecord(
                import_id=import_id,
                group_id=group.group_id,
                source_type=probe.source_type,
                source_label=probe.source_label,
                **export_time_fields(probe.export_time, confirmed, now),
                manifest_hash=probe.manifest_hash,
                resource_root=probe.resource_root,
                status=ImportStatus.STAGING,
                imported_at_ms=now,
                observed_group_name=probe.group_name or None,
            )
        )
        priority_key = import_priority_key(export_time, staging.imported_at_ms)
        has_prior = bool(existing_committed)
        compiled_lexicon: CompiledLexicon | None = None
        if self._lexicon_repo is not None:
            active_lex_rules = self._lexicon_repo.list_rules(group.group_id, active_only=True)
            if active_lex_rules:
                compiled_lexicon = compile_lexicon_rules(active_lex_rules)

        input_count = 0
        parsed_count = 0
        duplicate_count = 0
        last_ts = 0
        conflict_count = 0
        malformed_diags: list[dict[str, Any]] = []
        chunk_integrity_issues: list[dict[str, Any]] = []
        member_acc: dict[MemberKey, MemberAccumulator] = {}
        asset_batch: dict[tuple[str, str], LocalAsset] = {}
        batch: list[ParsedRecord] = []

        try:
            for item in self._adapter.iter_records(
                source_path,
                group.group_id,
                integrity_out=chunk_integrity_issues,
            ):
                input_count += 1
                if isinstance(item, MalformedDiagnostic):
                    if len(malformed_diags) < 200:
                        malformed_diags.append(item.model_dump(mode="json"))
                    continue

                parsed_count += 1
                last_ts = max(last_ts, item.message.ts_ms)
                accumulate_member(member_acc, item)
                for cand in item.asset_candidates:
                    key = (cand.md5, cand.relative_path)
                    if key not in asset_batch:
                        asset_batch[key] = LocalAsset(
                            group_id=group.group_id,
                            md5=cand.md5,
                            import_id=import_id,
                            asset_type=cand.asset_type,
                            sub_type=cand.sub_type,
                            relative_path=cand.relative_path,
                            declared_size=cand.declared_size,
                            width=cand.width,
                            height=cand.height,
                        )

                batch.append(item)
                if len(batch) >= _BATCH_SIZE:
                    dups, conflicts = self._message_repo.persist_import_batch(
                        group.group_id,
                        import_id,
                        batch,
                        import_priority_key=priority_key,
                        has_prior_committed_messages=has_prior,
                        compiled_lexicon=compiled_lexicon,
                    )
                    duplicate_count += dups
                    conflict_count += conflicts
                    batch.clear()
                    if asset_batch:
                        self._asset_repo.upsert_assets(list(asset_batch.values()))
                        asset_batch.clear()
                    prog = (
                        min(0.85, parsed_count / probe.declared_total_messages)
                        if probe.declared_total_messages
                        else 0.5
                    )
                    self._job_runner.report_progress(
                        job.job_id,
                        prog,
                        checkpoint={"parsed_records": parsed_count, "retry_params": retry_params},
                    )

            if batch:
                dups, conflicts = self._message_repo.persist_import_batch(
                    group.group_id,
                    import_id,
                    batch,
                    import_priority_key=priority_key,
                    has_prior_committed_messages=has_prior,
                    compiled_lexicon=compiled_lexicon,
                )
                duplicate_count += dups
                conflict_count += conflicts
                batch.clear()
            if asset_batch:
                self._asset_repo.upsert_assets(list(asset_batch.values()))
                asset_batch.clear()

            if confirmed is not None and confirmed.export_time_ms is not None:
                require_after_last_message(confirmed.export_time_ms, last_ts)

            profiles, observations = build_member_records(
                group.group_id,
                import_id,
                member_acc,
                export_time.export_time_ms,
                export_time.source,
                export_time.confidence,
            )
            ts_ranges = {mk: (a.first_ts_ms, a.last_ts_ms) for mk, a in member_acc.items()}
            self._member_repo.upsert_members_and_observations(
                group.group_id,
                import_id,
                profiles,
                observations,
                member_ts_ranges=ts_ranges,
            )
            self._message_repo.materialize_interactions_for_import(group.group_id, import_id)

            diagnostics: dict[str, Any] = {
                "declared_total_messages": probe.declared_total_messages,
                "malformed_count": input_count - parsed_count,
                "conflict_count": conflict_count,
                "malformed_samples": malformed_diags,
            }
            if chunk_integrity_issues:
                diagnostics["chunk_integrity_mismatches"] = chunk_integrity_issues

            committed = self._group_repo.commit_import(
                import_id,
                input_record_count=input_count,
                parsed_record_count=parsed_count,
                duplicate_record_count=duplicate_count,
                diagnostics=diagnostics,
            )
            if self._metric_cache is not None:
                self._metric_cache.invalidate_for_group_import_change(group.group_id)
            taken_names = {d.name for d in self._dataset_repo.list_datasets(group.group_id)}
            dataset = self._dataset_repo.create_dataset(
                Dataset(
                    dataset_id=DatasetId(f"ds_{uuid.uuid4().hex[:12]}"),
                    group_id=group.group_id,
                    name=dataset_name or default_dataset_name(group, member_acc, taken_names),
                    import_ids=(import_id,),
                    created_at_ms=_now_ms(),
                )
            )
            counts = self._dataset_repo.open_view(dataset.dataset_id).get_counts()
            done_job = self._job_runner.succeed(
                job.job_id,
                checkpoint={
                    "import_id": str(import_id),
                    "dataset_id": str(dataset.dataset_id),
                    "parsed_records": parsed_count,
                },
            )
            return ImportExecutionResult(
                group=group,
                import_record=committed,
                dataset=dataset,
                job=done_job,
                counts=counts,
            )
        except BaseException as exc:
            self._group_repo.delete_import(import_id)
            self._job_runner.fail(
                job.job_id,
                type(exc).__name__,
                checkpoint={"stage": "failed", "retry_params": retry_params},
            )
            raise

    def prepare_retry_job(self, job_id: JobId) -> tuple[JobRecord, dict[str, Any] | None]:
        """Transition a FAILED/CANCELLED job back to PENDING and extract retry parameters."""
        pending = self._job_runner.retry(job_id)
        if pending.job_type == "import":
            raw_params = pending.checkpoint_json.get("retry_params")
            if isinstance(raw_params, dict) and isinstance(raw_params.get("source_path"), str):
                return pending, dict(raw_params)
        return pending, None

    def execute_scheduled_retry(self, job_id: JobId, retry_params: dict[str, Any]) -> None:
        """Run a scheduled import retry in the background until SUCCEEDED or FAILED."""
        try:
            self.import_source(
                str(retry_params["source_path"]),
                user_confirmed_export_time_ms=(
                    int(retry_params["user_confirmed_export_time_ms"])
                    if retry_params.get("user_confirmed_export_time_ms") is not None
                    else None
                ),
                override_declared=bool(retry_params.get("override_declared", False)),
                allow_duplicate=bool(retry_params.get("allow_duplicate", False)),
                dataset_name=(
                    str(retry_params["dataset_name"])
                    if retry_params.get("dataset_name") is not None
                    else None
                ),
                existing_job_id=job_id,
            )
        except Exception as exc:
            current = self._job_runner.get(job_id)
            if current.status.value in {"PENDING", "RUNNING"}:
                self._job_runner.fail(
                    job_id,
                    type(exc).__name__,
                    checkpoint={"stage": "failed", "retry_params": retry_params},
                )

    def delete_import(self, import_id: ImportId, *, delete_frozen_plans: bool = False) -> bool:
        imp = self._group_repo.get_import(import_id)
        if imp is None:
            raise NotFoundError(f"Import not found: {import_id}")
        quoting = self._quote_auditor.audit(imp.group_id, import_id).affected
        self._quote_auditor.settle(imp.group_id)
        self._group_repo.delete_import(
            import_id, delete_frozen_plans=delete_frozen_plans, quoting_plan_ids=quoting
        )
        if self._metric_cache is not None:
            self._metric_cache.invalidate_for_group_import_change(imp.group_id)
        return True

    def list_groups(self) -> list[Group]:
        return self._group_repo.list_groups()

    def list_imports(self, group_id: GroupId) -> list[ImportRecord]:
        return self._group_repo.list_imports(group_id)

    def create_dataset(
        self,
        group_id: GroupId,
        name: str,
        import_ids: list[ImportId],
        *,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
    ) -> Dataset:
        if not import_ids:
            raise GroupMismatchError("Dataset must select at least one import")
        require_window(start_ts_ms, end_ts_ms)
        for imp_id in import_ids:
            imp = self._group_repo.get_import(imp_id)
            if imp is None or imp.status != ImportStatus.COMMITTED:
                raise NotFoundError(f"Import not found: {imp_id}")
            if imp.group_id != group_id:
                raise GroupMismatchError(
                    f"Import {imp_id} belongs to group {imp.group_id}, not {group_id}"
                )
        ds = Dataset(
            dataset_id=DatasetId(f"ds_{uuid.uuid4().hex[:12]}"),
            group_id=group_id,
            name=name,
            import_ids=tuple(dict.fromkeys(import_ids)),
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            created_at_ms=_now_ms(),
        )
        return self._dataset_repo.create_dataset(ds)

    def list_datasets(self, group_id: GroupId) -> list[Dataset]:
        return self._dataset_repo.list_datasets(group_id)

    def get_dataset_summary(
        self,
        dataset_id: DatasetId,
        *,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> DatasetSummary:
        return build_dataset_summary(self._dataset_repo.open_view(dataset_id), mode=mode)

    def list_dataset_messages(
        self,
        dataset_id: DatasetId,
        *,
        mode: DisplayMode = DisplayMode.WORKBENCH,
        limit: int = 50,
        offset: int = 0,
    ) -> list[PresentedMessage]:
        return list_presented_messages(
            self._dataset_repo.open_view(dataset_id), mode=mode, limit=limit, offset=offset
        )

    def list_group_members(
        self,
        group_id: GroupId,
        *,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> list[PresentedMember]:
        members = self._member_repo.list_members(group_id)
        presenter = IdentityPresenter(members)
        return [present_member(m, presenter, mode) for m in members]

    def update_member_governance(
        self,
        group_id: GroupId,
        member_key: MemberKey,
        *,
        custom_display_name: str | None = None,
        clear_custom_display_name: bool = False,
        hide_in_share: bool | None = None,
        is_bot_confirmed: bool | None = None,
    ) -> PresentedMember:
        updated = self._member_repo.update_member_governance(
            group_id,
            member_key,
            custom_display_name=custom_display_name,
            clear_custom_display_name=clear_custom_display_name,
            hide_in_share=hide_in_share,
            is_bot_confirmed=is_bot_confirmed,
        )
        if (
            custom_display_name is not None
            or clear_custom_display_name
            or hide_in_share is not None
        ):
            self._group_repo.bump_version(group_id, "identity_version")
            if self._metric_cache is not None:
                self._metric_cache.invalidate_for_identity_change(group_id)
        if is_bot_confirmed is not None:
            self._group_repo.bump_version(group_id, "bot_roster_version")
            if self._metric_cache is not None:
                self._metric_cache.invalidate_for_bot_roster_change(group_id)
        presenter = IdentityPresenter([updated])
        return present_member(updated, presenter, DisplayMode.WORKBENCH)
