"""Value objects for multi-import history, conflict audits, and export-time governance."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.entities import CanonicalMessage, ImportRecord
from app.domain.enums import MemberObservationField
from app.domain.ids import DatasetId, ImportId, MemberKey, MsgId


@dataclass(frozen=True)
class ImportContribution:
    """How one import contributes to a (merged) dataset."""

    import_id: ImportId
    source_unique_count: int
    exclusive_count: int
    shared_count: int
    effective_count: int
    effective_share: float
    first_ts_ms: int | None
    last_ts_ms: int | None


@dataclass(frozen=True)
class ImportOverlapPair:
    """Message overlap between two imports of the same group."""

    import_a: ImportId
    import_b: ImportId
    shared_count: int
    jaccard: float
    share_of_a: float
    share_of_b: float


@dataclass(frozen=True)
class MergeBreakdown:
    """Per-import contribution and pairwise overlap for a dataset scope."""

    unique_message_count: int
    overlapped_message_count: int
    overlap_rate: float
    window_excluded_record_count: int
    contributions: tuple[ImportContribution, ...]
    overlaps: tuple[ImportOverlapPair, ...]
    #: First and last message of the imports, whatever part of them the dataset covers.
    first_ts_ms: int | None = None
    last_ts_ms: int | None = None


@dataclass(frozen=True)
class ConflictSource:
    """One import's variant of a conflicting message, ordered by arbitration priority."""

    msg_id: MsgId
    import_id: ImportId
    message: CanonicalMessage


@dataclass(frozen=True)
class MediaPathDifference:
    """Same MD5 stored under different relative paths by different imports."""

    md5: str
    asset_type: str
    sub_type: str | None
    paths_by_import: dict[ImportId, tuple[str, ...]]


@dataclass(frozen=True)
class ObservedValue:
    """One observed member attribute value inside a single import."""

    member_key: MemberKey
    import_id: ImportId
    field_type: MemberObservationField
    value: str


@dataclass(frozen=True)
class AffectedDataset:
    dataset_id: DatasetId
    name: str
    remaining_import_count: int


@dataclass(frozen=True)
class AffectedPlan:
    plan_id: str
    title: str
    status: str


@dataclass(frozen=True)
class DeleteImpact:
    """Exact dry-run of what deleting one import would remove or roll back."""

    import_id: ImportId
    exclusive_message_count: int
    shared_message_count: int
    variant_rollback_count: int
    exclusive_asset_count: int
    exclusive_member_count: int
    datasets: tuple[AffectedDataset, ...] = field(default_factory=tuple)
    plans: tuple[AffectedPlan, ...] = field(default_factory=tuple)
    # Older reports whose excerpts might stem from the import; deletion never touches them.
    uncertain_plans: tuple[AffectedPlan, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ExportTimeChange:
    """Result of confirming, correcting, or reverting an import's export time."""

    record: ImportRecord
    recalculated_message_count: int
    changed_active_variant_count: int
    refreshed_observation_count: int
    removed_pin_count: int
