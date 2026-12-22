"""Service-layer results for two-period and cross-dataset comparison (ADR-004 §4-§7)."""

from __future__ import annotations

from dataclasses import dataclass

from app.composite.attribution import (
    ATTRIBUTION_DISCLAIMER,
    COMPARE_ALGORITHM_VERSION,
    BucketAttribution,
    Decomposition,
    NetworkAttribution,
    TopicAttribution,
)
from app.composite.comparability import ComparabilityCheck
from app.composite.comparison_metrics import CompositionDelta, Concentration, MetricDelta
from app.composite.periods import PeriodPreset
from app.domain.enums import AvailabilityStatus, EvidenceTier, InteractionScope
from app.services.models import PresentedMember, PresentedMessage


@dataclass(frozen=True)
class PeriodSide:
    label: str
    start_date: str
    end_date: str
    start_ts_ms: int
    end_ts_ms: int
    calendar_days: int
    active_days: int


@dataclass(frozen=True)
class ChangeExplanation:
    availability: AvailabilityStatus
    diagnostic_reason: str | None
    total: Decomposition | None
    per_capita: Decomposition | None
    topics: TopicAttribution | None
    network: NetworkAttribution | None
    evidence_tier: EvidenceTier = EvidenceTier.RECORDED_FACT
    disclaimer: str = ATTRIBUTION_DISCLAIMER


@dataclass(frozen=True)
class PeriodComparison:
    dataset_id: str
    preset: PeriodPreset
    interaction_scope: InteractionScope
    timezone: str
    period_a: PeriodSide
    period_b: PeriodSide
    checks: tuple[ComparabilityCheck, ...]
    metrics: tuple[MetricDelta, ...]
    composition: tuple[CompositionDelta, ...]
    hours: BucketAttribution
    weekdays: BucketAttribution
    explanation: ChangeExplanation
    members: dict[str, PresentedMember]
    algorithm_version: str = COMPARE_ALGORITHM_VERSION


@dataclass(frozen=True)
class EvidenceResult:
    dataset_id: str
    total: int
    items: list[PresentedMessage]


@dataclass(frozen=True)
class DatasetSide:
    """Group-level side descriptor; deliberately has no member, message, term, or MD5 field."""

    dataset_id: str
    dataset_name: str
    group_id: str
    group_name: str
    timezone: str
    import_count: int
    first_date: str | None
    last_date: str | None
    span_days: int
    active_days: int
    concentration: Concentration


@dataclass(frozen=True)
class DatasetComparison:
    interaction_scope: InteractionScope
    same_group: bool
    side_a: DatasetSide
    side_b: DatasetSide
    checks: tuple[ComparabilityCheck, ...]
    metrics: tuple[MetricDelta, ...]
    composition: tuple[CompositionDelta, ...]
    hours: BucketAttribution
    weekdays: BucketAttribution
    overlap_days: int
    shared_import_count: int | None
    shared_message_count: int | None
    identity_isolation: str = "strict"
    member_level_available: bool = False
    evidence_tier: EvidenceTier = EvidenceTier.RECORDED_FACT
    algorithm_version: str = COMPARE_ALGORITHM_VERSION
