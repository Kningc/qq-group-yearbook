"""DTOs for multi-import history, conflict audits, and export-time confirmation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas.dto import DatasetDto, ImportCountsDto, ImportRecordDto, MemberDto
from app.domain.enums import ExportTimeSource, MemberObservationField, TimeConfidence

ConflictCategory = Literal["message_fact", "field_completion", "identity_observation", "media_path"]


class _FromService(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ImportContributionDto(_FromService):
    import_id: str
    source_unique_count: int
    exclusive_count: int
    shared_count: int
    effective_count: int
    effective_share: float
    first_ts_ms: int | None = None
    last_ts_ms: int | None = None


class ImportOverlapDto(_FromService):
    import_a: str
    import_b: str
    shared_count: int
    jaccard: float
    share_of_a: float
    share_of_b: float


class MergePreviewRequest(BaseModel):
    import_ids: list[str] = Field(min_length=1)
    start_ts_ms: int | None = None
    end_ts_ms: int | None = None


class DatasetHistoryResponse(BaseModel):
    algorithm_version: str
    dataset: DatasetDto | None = None
    counts: ImportCountsDto
    unique_message_count: int
    overlapped_message_count: int
    overlap_rate: float
    conflict_message_count: int
    window_excluded_record_count: int
    #: First and last message of the chosen imports, also outside of the time window.
    first_ts_ms: int | None = None
    last_ts_ms: int | None = None
    imports: list[ImportRecordDto]
    contributions: list[ImportContributionDto]
    overlaps: list[ImportOverlapDto]


class DatasetPatchRequest(BaseModel):
    name: str | None = None
    import_ids: list[str] | None = None
    start_ts_ms: int | None = None
    end_ts_ms: int | None = None
    clear_window: bool = False


class PresentedVariantDto(_FromService):
    variant_hash: str
    import_ids: list[str]
    is_effective: bool
    is_recalled: bool
    is_system: bool
    ts_ms: int
    member_key: str
    sender_display_name: str
    rendered_text: str
    reply_to_msg_id: str | None = None
    element_types: list[str]


class MessageConflictDto(_FromService):
    msg_id: str
    ts_ms: int
    category: ConflictCategory
    contradicting_fields: list[str]
    completing_fields: list[str]
    effective_import_id: str
    decided_by: Literal["high_confidence", "export_time", "imported_at", "import_id"]
    decision_text: str
    variants: list[PresentedVariantDto]


class IdentityDifferenceDto(_FromService):
    member_key: str
    display_name: str
    field_type: MemberObservationField
    values_by_import: dict[str, list[str]]


class MediaPathAuditDto(_FromService):
    md5: str
    asset_type: str
    sub_type: str | None = None
    paths_by_import: dict[str, list[str]]
    available_by_import: dict[str, bool]


class ConflictAuditResponse(BaseModel):
    algorithm_version: str
    dataset_id: str
    category: ConflictCategory
    totals: dict[str, int]
    total: int
    imports: list[ImportRecordDto]
    messages: list[MessageConflictDto]
    identities: list[IdentityDifferenceDto]
    media_paths: list[MediaPathAuditDto]
    members: dict[str, MemberDto]


class ExportTimePatchRequest(BaseModel):
    export_time_ms: int | None = Field(default=None, ge=0)
    override_declared: bool = False
    revert: bool = False


class ExportTimePatchResponse(BaseModel):
    import_record: ImportRecordDto
    recalculated_message_count: int
    changed_active_variant_count: int
    refreshed_observation_count: int
    removed_pin_count: int


class ObservationPointDto(_FromService):
    import_id: str
    source_label: str
    observed_at_ms: int | None = None
    observed_time_source: ExportTimeSource
    observed_time_confidence: TimeConfidence
    status: Literal["observed", "absent_in_export", "member_not_in_export"]
    values: list[str]


class ObservedTransitionDto(_FromService):
    from_import_id: str
    to_import_id: str
    from_observed_at_ms: int
    to_observed_at_ms: int
    from_values: list[str]
    to_values: list[str]


class ObservationTrackDto(_FromService):
    member_key: str
    display_name: str
    field_type: MemberObservationField
    has_difference: bool
    points: list[ObservationPointDto]
    transitions: list[ObservedTransitionDto]


class ObservationHistoryResponse(BaseModel):
    algorithm_version: str
    dataset_id: str
    mode: Literal["ordered", "unordered_snapshots", "single_import"]
    downgrade_reason: str | None = None
    disclaimer: str
    imports: list[ImportRecordDto]
    tracks: list[ObservationTrackDto]
    members: dict[str, MemberDto]


class AffectedDatasetDto(_FromService):
    dataset_id: str
    name: str
    remaining_import_count: int


class AffectedPlanDto(_FromService):
    plan_id: str
    title: str
    status: str


class DeleteImpactResponse(_FromService):
    import_id: str
    exclusive_message_count: int
    shared_message_count: int
    variant_rollback_count: int
    exclusive_asset_count: int
    exclusive_member_count: int
    datasets: list[AffectedDatasetDto]
    plans: list[AffectedPlanDto]
    uncertain_plans: list[AffectedPlanDto]
