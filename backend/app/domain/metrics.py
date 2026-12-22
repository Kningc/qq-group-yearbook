"""Declarative metric specification, six-state result envelope, and deterministic ranking."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import AvailabilityStatus, EvidenceTier, MetricClass, MetricLayer

T = TypeVar("T")


class MetricSpec(BaseModel):
    """Declarative metadata registered by every metric plugin."""

    model_config = ConfigDict(frozen=True)

    metric_id: str
    domain: str
    layer: MetricLayer
    metric_class: MetricClass
    depends_on: tuple[str, ...] = ()
    depends_on_bot_roster: bool = False
    depends_on_lexicon: bool = False
    required_fields: tuple[str, ...] = ()
    min_sample: int = 1
    evidence_tier: EvidenceTier = EvidenceTier.RECORDED_FACT
    supports_personal: bool = False
    algorithm_version: str = "1.0.0"


class TieBreakKey(BaseModel):
    """Unified deterministic ranking key: primary desc, first_ts_ms asc, canonical_key asc."""

    model_config = ConfigDict(frozen=True)

    primary_value: float
    first_ts_ms: int
    canonical_key: str

    def sort_tuple(self) -> tuple[float, int, str]:
        return (-self.primary_value, self.first_ts_ms, self.canonical_key)


class RankingItem(BaseModel, Generic[T]):
    """Single item in a deterministic competition-ranked leaderboard."""

    model_config = ConfigDict(frozen=True)

    rank: int
    canonical_key: str
    primary_value: float
    first_ts_ms: int
    payload: T
    is_tied: bool = False


class MetricResult(BaseModel, Generic[T]):
    """Standard envelope returned by every metric computation."""

    model_config = ConfigDict(frozen=True)

    metric_id: str
    availability: AvailabilityStatus
    data: T | None = None
    denominators: dict[str, int | float] = Field(default_factory=dict)
    coverage_ratio: float | None = None
    tie_break_rule: str = "primary_desc,first_ts_ms_asc,canonical_key_asc"
    drilldown_query: dict[str, Any] | None = None
    diagnostic_reason: str | None = None
