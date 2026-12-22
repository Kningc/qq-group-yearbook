"""Pydantic DTOs for M1 workbench metrics, search, context, bot confirmation, and HTML preview."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.api.schemas.dto import MemberDto, PresentedMessageDto
from app.domain.enums import (
    AvailabilityStatus,
    ComputeStatus,
    EvidenceTier,
    MetricClass,
    MetricLayer,
)


class MetricEnvelopeDto(BaseModel):
    metric_id: str
    domain: str
    layer: MetricLayer
    metric_class: MetricClass
    evidence_tier: EvidenceTier
    compute_status: ComputeStatus
    availability: AvailabilityStatus
    cache_hit: bool
    data: dict[str, Any] | None = None
    denominators: dict[str, int | float] = Field(default_factory=dict)
    coverage_ratio: float | None = None
    tie_break_rule: str
    diagnostic_reason: str | None = None


class DatasetMetricsResponse(BaseModel):
    dataset_id: str
    domain: str
    metrics: dict[str, MetricEnvelopeDto]
    members: dict[str, MemberDto]


class SearchTermPlanDto(BaseModel):
    raw: str
    normalized: str
    route: str


class DatasetSearchResponse(BaseModel):
    dataset_id: str
    total: int
    elapsed_ms: float
    query_plan: list[SearchTermPlanDto]
    items: list[PresentedMessageDto]


class MessageContextResponse(BaseModel):
    dataset_id: str
    target_msg_id: str
    target_index: int
    items: list[PresentedMessageDto]


class BotConfirmItemDto(BaseModel):
    member_key: str
    is_bot_confirmed: bool


class BotConfirmRequest(BaseModel):
    confirmations: list[BotConfirmItemDto]


class BotConfirmResponse(BaseModel):
    group_id: str
    invalidated_cache_entries: int
    members: list[MemberDto]


class PreviewSceneBundleDto(BaseModel):
    schemaVersion: str  # noqa: N815
    themeId: str  # noqa: N815
    groupTitle: str  # noqa: N815
    periodLabel: str  # noqa: N815
    frozen: bool
    cards: list[dict[str, Any]]
    privacyWarnings: list[str] = Field(default_factory=list)  # noqa: N815
