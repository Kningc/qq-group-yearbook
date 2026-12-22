"""Pydantic DTOs for M2.2 three-scope networks, relationship evolution, and pair comparison."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.api.schemas.dto import MemberDto, PresentedMessageDto
from app.domain.enums import AvailabilityStatus, InteractionScope


class NetworkViewResponse(BaseModel):
    dataset_id: str
    scope: InteractionScope
    layer: str
    min_weight: float
    availability: AvailabilityStatus
    diagnostic_reason: str | None = None
    partition: dict[str, int] = Field(default_factory=dict)
    reconciliation_ok: bool = True
    summary: dict[str, Any] = Field(default_factory=dict)
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    communities: list[dict[str, Any]] = Field(default_factory=list)
    bridge_members: list[dict[str, Any]] = Field(default_factory=list)
    view_edges: list[dict[str, Any]] = Field(default_factory=list)
    total_layer_edges: int = 0
    members: dict[str, MemberDto] = Field(default_factory=dict)


class NetworkEvolutionResponse(BaseModel):
    dataset_id: str
    availability: AvailabilityStatus
    granularity: str
    scope: str
    touched_months: list[str] = Field(default_factory=list)
    complete_months: list[str] = Field(default_factory=list)
    window_days: int | None = None
    excluded_partial_days: int = 0
    periods: list[dict[str, Any]] = Field(default_factory=list)
    core_trajectories: list[dict[str, Any]] = Field(default_factory=list)
    pair_trajectories: list[dict[str, Any]] = Field(default_factory=list)
    diagnostic_reason: str | None = None
    members: dict[str, MemberDto] = Field(default_factory=dict)


class PairComparisonResponse(BaseModel):
    dataset_id: str
    scope: InteractionScope
    member_a: str
    member_b: str
    total_interactions: int
    a_to_b: dict[str, int]
    b_to_a: dict[str, int]
    reciprocity_balance: float
    direction_diff: int
    latency_a_replies_b: dict[str, Any]
    latency_b_replies_a: dict[str, Any]
    shared_topics: list[dict[str, Any]] = Field(default_factory=list)
    representative_messages: list[PresentedMessageDto] = Field(default_factory=list)
    members: dict[str, MemberDto] = Field(default_factory=dict)
