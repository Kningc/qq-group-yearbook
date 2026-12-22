"""DTOs for two-period change explanation and cross-dataset comparison (M4)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas.dto import MemberDto, PresentedMessageDto
from app.domain.enums import AvailabilityStatus, EvidenceTier, InteractionScope

PeriodPresetName = Literal["halves", "adjacent_months", "adjacent_weeks", "custom"]
CompareScope = Literal["all", "human_only", "bot_human"]


class _FromService(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DateRangeDto(BaseModel):
    start_date: date
    end_date: date


class ComparePeriodsRequest(BaseModel):
    dataset_id: str
    preset: PeriodPresetName = "halves"
    anchor: str | None = Field(
        default=None, description="对比期所在的自然月 YYYY-MM，或自然周的周一 YYYY-MM-DD"
    )
    period_a: DateRangeDto | None = None
    period_b: DateRangeDto | None = None
    interaction_scope: CompareScope = "all"
    timezone: str | None = None


class CompareDatasetsRequest(BaseModel):
    dataset_a: str
    dataset_b: str
    interaction_scope: CompareScope = "all"
    timezone: str | None = None


class PeriodOptionsResponse(_FromService):
    coverage_start: date | None = None
    coverage_end: date | None = None
    coverage_days: int
    complete_months: list[str]
    complete_weeks: list[str]
    available_presets: list[PeriodPresetName]


class PeriodSideDto(_FromService):
    label: str
    start_date: str
    end_date: str
    start_ts_ms: int
    end_ts_ms: int
    calendar_days: int
    active_days: int


class ComparabilityCheckDto(_FromService):
    code: str
    label: str
    level: Literal["ok", "info", "warn", "block"]
    message: str
    value_a: str
    value_b: str


class MetricDeltaDto(_FromService):
    key: str
    label: str
    section: Literal["volume", "content", "media", "network"]
    unit: Literal["count", "per_day", "per_member", "ratio", "per_100"]
    value_a: float | None = None
    value_b: float | None = None
    delta: float | None = None
    pct_change: float | None = None
    pct_reason: Literal["BASE_ZERO", "NOT_APPLICABLE"] | None = None
    availability: AvailabilityStatus


class CompositionDeltaDto(_FromService):
    key: str
    label: str
    count_a: int
    count_b: int
    share_a: float | None = None
    share_b: float | None = None
    delta_share: float | None = None


class BucketDeltaDto(_FromService):
    bucket: int
    count_a: int
    count_b: int
    delta: int
    share_a: float | None = None
    share_b: float | None = None
    per_day_a: float | None = None
    per_day_b: float | None = None
    delta_per_day: float | None = None


class BucketAttributionDto(_FromService):
    buckets: list[BucketDeltaDto]
    rank_basis: Literal["delta", "delta_per_day"]
    top_increase: list[int]
    top_decrease: list[int]
    distribution_shift: float | None = None


class MemberContributionDto(_FromService):
    member_key: str
    display_name: str = ""
    value_a: int
    value_b: int
    contribution: float
    share_of_delta: float | None = None
    share_of_group: float


class GroupContributionDto(_FromService):
    group: Literal["continuing", "lost", "new"]
    member_count: int
    value_a: int
    value_b: int
    contribution: float
    share_of_delta: float | None = None
    top_members: list[MemberContributionDto]
    others_count: int
    others_contribution: float


class DecompositionDto(_FromService):
    value_a: float
    value_b: float
    delta: float
    residual: float
    reference: Literal["continuing_mean", "none", "not_needed"]
    groups: list[GroupContributionDto]


class TermDeltaDto(_FromService):
    term: str
    count_a: int
    count_b: int
    rate_a: float
    rate_b: float
    delta_rate: float
    pct_change: float | None = None
    rank_a: int | None = None
    rank_b: int | None = None
    users_a: int
    users_b: int


class TopicAttributionDto(_FromService):
    availability: AvailabilityStatus
    diagnostic_reason: str | None = None
    analyzable_a: int
    analyzable_b: int
    rising: list[TermDeltaDto]
    cooling: list[TermDeltaDto]
    entered: list[TermDeltaDto]
    exited: list[TermDeltaDto]


class PairDeltaDto(_FromService):
    member_a: str
    member_b: str
    count_a: int
    count_b: int
    delta: int
    status: Literal["new", "strengthened", "weakened", "vanished"]
    share_of_delta: float | None = None


class CoreRankChangeDto(_FromService):
    member_key: str
    rank_a: int | None = None
    rank_b: int | None = None
    pagerank_a: float | None = None
    pagerank_b: float | None = None
    rank_change: int | None = None


class NetworkAttributionDto(_FromService):
    availability: AvailabilityStatus
    diagnostic_reason: str | None = None
    interactions_a: int
    interactions_b: int
    increased_pairs: list[PairDeltaDto]
    decreased_pairs: list[PairDeltaDto]
    core_changes: list[CoreRankChangeDto]


class ChangeExplanationDto(_FromService):
    availability: AvailabilityStatus
    diagnostic_reason: str | None = None
    evidence_tier: EvidenceTier
    disclaimer: str
    total: DecompositionDto | None = None
    per_capita: DecompositionDto | None = None
    topics: TopicAttributionDto | None = None
    network: NetworkAttributionDto | None = None


class ComparePeriodsResponse(BaseModel):
    algorithm_version: str
    dataset_id: str
    preset: PeriodPresetName
    interaction_scope: InteractionScope
    timezone: str
    period_a: PeriodSideDto
    period_b: PeriodSideDto
    checks: list[ComparabilityCheckDto]
    metrics: list[MetricDeltaDto]
    composition: list[CompositionDeltaDto]
    hours: BucketAttributionDto
    weekdays: BucketAttributionDto
    explanation: ChangeExplanationDto
    members: dict[str, MemberDto]


class CompareEvidenceRequest(BaseModel):
    """Selectors combine with AND and mirror the predicates used by the comparison itself."""

    dataset_id: str
    start_ts_ms: int
    end_ts_ms: int
    interaction_scope: CompareScope = "all"
    timezone: str | None = None
    member_key: str | None = None
    hour: int | None = Field(default=None, ge=0, le=23)
    weekday: int | None = Field(default=None, ge=0, le=6, description="0 = 周一")
    term: str | None = None
    pair: tuple[str, str] | None = None
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class CompareEvidenceResponse(BaseModel):
    dataset_id: str
    total: int
    items: list[PresentedMessageDto]


class ConcentrationDto(_FromService):
    speaker_count: int
    top1_share: float | None = None
    top3_share: float | None = None
    top10_share: float | None = None
    members_for_80_pct: int | None = None
    pareto_member_share: float | None = None
    gini: float | None = None


class DatasetSideDto(_FromService):
    dataset_id: str
    dataset_name: str
    group_id: str
    group_name: str
    timezone: str
    import_count: int
    first_date: str | None = None
    last_date: str | None = None
    span_days: int
    active_days: int
    concentration: ConcentrationDto


class CompareDatasetsResponse(_FromService):
    """Group-level aggregates only: no member, message, term, or MD5 field exists here."""

    algorithm_version: str
    interaction_scope: InteractionScope
    same_group: bool
    identity_isolation: Literal["strict"]
    member_level_available: Literal[False]
    evidence_tier: EvidenceTier
    side_a: DatasetSideDto
    side_b: DatasetSideDto
    checks: list[ComparabilityCheckDto]
    metrics: list[MetricDeltaDto]
    composition: list[CompositionDeltaDto]
    hours: BucketAttributionDto
    weekdays: BucketAttributionDto
    overlap_days: int
    shared_import_count: int | None = None
    shared_message_count: int | None = None
