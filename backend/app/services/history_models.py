"""Service-layer presentation models for multi-import history and conflict audits (M4)."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.composite.variant_diff import DifferenceCategory
from app.domain.entities import Dataset, ImportCounts, ImportRecord
from app.domain.enums import ExportTimeSource, MemberObservationField, TimeConfidence
from app.domain.history import MergeBreakdown
from app.domain.ids import SafeDisplayName
from app.services.models import PresentedMember

HISTORY_ALGORITHM_VERSION = "4.0.0"


@dataclass(frozen=True)
class DatasetHistory:
    dataset: Dataset
    counts: ImportCounts
    breakdown: MergeBreakdown
    imports: list[ImportRecord]
    conflict_message_count: int
    algorithm_version: str = HISTORY_ALGORITHM_VERSION


@dataclass(frozen=True)
class PresentedVariant:
    variant_hash: str
    import_ids: list[str]
    is_effective: bool
    is_recalled: bool
    is_system: bool
    ts_ms: int
    member_key: str
    sender_display_name: SafeDisplayName
    rendered_text: str
    reply_to_msg_id: str | None
    element_types: list[str]


@dataclass(frozen=True)
class MessageConflict:
    msg_id: str
    ts_ms: int
    category: DifferenceCategory
    contradicting_fields: list[str]
    completing_fields: list[str]
    effective_import_id: str
    decided_by: str
    decision_text: str
    variants: list[PresentedVariant]


@dataclass(frozen=True)
class IdentityDifference:
    member_key: str
    display_name: SafeDisplayName
    field_type: MemberObservationField
    values_by_import: dict[str, list[str]]


@dataclass(frozen=True)
class MediaPathAudit:
    md5: str
    asset_type: str
    sub_type: str | None
    paths_by_import: dict[str, list[str]]
    available_by_import: dict[str, bool]


@dataclass(frozen=True)
class ConflictAudit:
    dataset_id: str
    category: DifferenceCategory
    totals: dict[str, int]
    total: int
    imports: list[ImportRecord]
    messages: list[MessageConflict] = field(default_factory=list)
    identities: list[IdentityDifference] = field(default_factory=list)
    media_paths: list[MediaPathAudit] = field(default_factory=list)
    members: dict[str, PresentedMember] = field(default_factory=dict)
    algorithm_version: str = HISTORY_ALGORITHM_VERSION


@dataclass(frozen=True)
class ObservationPoint:
    import_id: str
    source_label: str
    observed_at_ms: int | None
    observed_time_source: ExportTimeSource
    observed_time_confidence: TimeConfidence
    status: str  # "observed" | "absent_in_export" | "member_not_in_export"
    values: list[str]


@dataclass(frozen=True)
class ObservedTransition:
    from_import_id: str
    to_import_id: str
    from_observed_at_ms: int
    to_observed_at_ms: int
    from_values: list[str]
    to_values: list[str]


@dataclass(frozen=True)
class MemberObservationTrack:
    member_key: str
    display_name: SafeDisplayName
    field_type: MemberObservationField
    has_difference: bool
    points: list[ObservationPoint]
    transitions: list[ObservedTransition]


@dataclass(frozen=True)
class ObservationHistory:
    dataset_id: str
    mode: str  # "ordered" | "unordered_snapshots" | "single_import"
    downgrade_reason: str | None
    disclaimer: str
    imports: list[ImportRecord]
    tracks: list[MemberObservationTrack]
    members: dict[str, PresentedMember]
    algorithm_version: str = HISTORY_ALGORITHM_VERSION
