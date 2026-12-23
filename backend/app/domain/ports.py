"""Hexagonal architecture port interfaces (Protocols)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Protocol

from app.domain.entities import (
    CanonicalMessage,
    Dataset,
    Group,
    ImportCounts,
    ImportRecord,
    InteractionEdge,
    JobRecord,
    LexiconHistoryEntry,
    LexiconRule,
    LocalAsset,
    MalformedDiagnostic,
    MemberObservation,
    MemberProfile,
    ParsedRecord,
    PinnedHighlight,
    SourceProbeResult,
)
from app.domain.enums import ComputeStatus, ImportStatus, InteractionScope, LexiconRuleType
from app.domain.ids import DatasetId, GroupId, ImportId, JobId, MemberKey, MsgId


class SourceAdapter(Protocol):
    """Port for reading QCE group chat exports (chunked JSONL or single JSON)."""

    def probe(self, source_path: str) -> SourceProbeResult: ...

    def iter_records(
        self,
        source_path: str,
        group_id: GroupId,
    ) -> Iterator[ParsedRecord | MalformedDiagnostic]: ...


class DatasetView(Protocol):
    """Read-only analytical view shielding single-import vs merged-import variants."""

    @property
    def dataset(self) -> Dataset: ...

    def iter_messages(
        self, member_keys: Sequence[MemberKey] = ()
    ) -> Iterator[CanonicalMessage]: ...

    def get_message(self, msg_id: MsgId) -> CanonicalMessage | None: ...

    def get_counts(self) -> ImportCounts: ...

    def count_same_second_seq_inversions(
        self,
        *,
        member_keys: tuple[MemberKey, ...] = (),
        elem_types: tuple[str, ...] = (),
    ) -> int: ...

    def iter_interactions(
        self,
        scope: InteractionScope = InteractionScope.ALL,
    ) -> Iterator[InteractionEdge]: ...

    def list_members(self) -> list[MemberProfile]: ...

    def list_member_names(self) -> list[str]: ...


class AssetResolver(Protocol):
    """Read-only resolver for local media assets (never exposed to Class-A FACT metrics)."""

    def resolve_local_path(self, group_id: GroupId, md5: str) -> str | None: ...

    def resolve_batch_availability(
        self,
        group_id: GroupId,
        md5s: list[str],
        *,
        dataset_import_ids: tuple[ImportId, ...] = (),
    ) -> dict[str, tuple[bool, bool]]: ...


class GroupRepository(Protocol):
    """Persistence port for groups and imports."""

    def get_or_create_group(self, peer_uid: str, group_name: str, now_ms: int) -> Group: ...

    def get_group(self, group_id: GroupId) -> Group | None: ...

    def list_groups(self) -> list[Group]: ...

    def create_staging_import(self, record: ImportRecord) -> ImportRecord: ...

    def commit_import(
        self,
        import_id: ImportId,
        input_record_count: int,
        parsed_record_count: int,
        duplicate_record_count: int,
        diagnostics: dict[str, object],
    ) -> ImportRecord: ...

    def fail_import(self, import_id: ImportId, diagnostics: dict[str, object]) -> None: ...

    def get_import(self, import_id: ImportId) -> ImportRecord | None: ...

    def list_imports(self, group_id: GroupId) -> list[ImportRecord]: ...

    def find_committed_by_manifest_hash(
        self,
        group_id: GroupId,
        manifest_hash: str,
    ) -> ImportRecord | None: ...

    def delete_import(self, import_id: ImportId) -> bool: ...


class MemberRepository(Protocol):
    """Persistence port for members and observations (no remark column)."""

    def upsert_members_and_observations(
        self,
        group_id: GroupId,
        import_id: ImportId,
        profiles: list[MemberProfile],
        observations: list[MemberObservation],
    ) -> None: ...

    def list_members(self, group_id: GroupId) -> list[MemberProfile]: ...

    def get_member(self, group_id: GroupId, member_key: MemberKey) -> MemberProfile | None: ...

    def update_member_governance(
        self,
        group_id: GroupId,
        member_key: MemberKey,
        *,
        custom_display_name: str | None = None,
        hide_in_share: bool | None = None,
        is_bot_confirmed: bool | None = None,
    ) -> MemberProfile: ...


class DatasetRepository(Protocol):
    """Persistence port for logical datasets."""

    def create_dataset(self, dataset: Dataset) -> Dataset: ...

    def get_dataset(self, dataset_id: DatasetId) -> Dataset | None: ...

    def list_datasets(self, group_id: GroupId) -> list[Dataset]: ...

    def open_view(self, dataset_id: DatasetId) -> DatasetView: ...


class AssetRepository(Protocol):
    """Persistence port for local_assets with same-MD5 cross-import backfill."""

    def upsert_assets(self, assets: list[LocalAsset]) -> None: ...

    def list_assets_by_md5(self, group_id: GroupId, md5: str) -> list[LocalAsset]: ...


class JobRepository(Protocol):
    """Persistence port for long-running job state machine."""

    def create_job(self, job: JobRecord) -> JobRecord: ...

    def get_job(self, job_id: JobId) -> JobRecord | None: ...

    def list_jobs(self, limit: int = 50) -> list[JobRecord]: ...

    def update_job(
        self,
        job_id: JobId,
        *,
        status: ComputeStatus,
        progress: float,
        checkpoint_json: dict[str, object],
        error_detail: str | None,
        updated_at_ms: int,
        target_id: str | None = None,
    ) -> JobRecord: ...

    def recover_dirty_running_jobs(self, now_ms: int) -> int: ...


class ImportStatusPort(Protocol):
    """Minimal status query helper."""

    def get_status(self, import_id: ImportId) -> ImportStatus | None: ...


class LexiconRepository(Protocol):
    """Persistence port for group-scoped lexicon rules and undo history."""

    def list_rules(self, group_id: GroupId, *, active_only: bool = True) -> list[LexiconRule]: ...

    def list_history(self, group_id: GroupId, *, limit: int = 50) -> list[LexiconHistoryEntry]: ...

    def add_rule(
        self,
        group_id: GroupId,
        rule_type: LexiconRuleType,
        source_term: str,
        *,
        target_terms: tuple[str, ...] = (),
        canonical_term: str | None = None,
        lexicon_version: int,
        now_ms: int,
    ) -> LexiconRule: ...

    def remove_rule(
        self,
        group_id: GroupId,
        rule_id: str,
        *,
        lexicon_version: int,
        now_ms: int,
    ) -> LexiconRule | None: ...

    def undo_last(
        self,
        group_id: GroupId,
        *,
        lexicon_version: int,
        now_ms: int,
    ) -> LexiconHistoryEntry | None: ...


class PinRepository(Protocol):
    """Persistence port for user-pinned highlights and memory items."""

    def list_pins(self, dataset_id: DatasetId) -> list[PinnedHighlight]: ...

    def add_pin(self, pin: PinnedHighlight) -> PinnedHighlight: ...

    def delete_pin(self, dataset_id: DatasetId, pin_id: str) -> bool: ...
