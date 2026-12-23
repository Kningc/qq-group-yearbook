"""Port contracts: MeasureContext, Metric DAG validator, ShareRedactor, PreviewBinder."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.domain.entities import AnalysisSnapshot
from app.domain.enums import MetricClass
from app.domain.errors import DomainError, UnverifiedAiDispatchError
from app.domain.metrics import MetricResult, MetricSpec
from app.domain.ports import AssetResolver, DatasetView
from app.domain.privacy import PrivacyPolicy


class MeasureContext(Protocol):
    """Isolated Class-A FACT computation context — physically omits AssetResolver."""

    @property
    def dataset_view(self) -> DatasetView: ...

    def dep(self, metric_id: str) -> MetricResult[Any]: ...


class DiagnosticMeasureContext(MeasureContext, Protocol):
    """Class-B asset availability context exposing read-only AssetResolver."""

    @property
    def asset_resolver(self) -> AssetResolver: ...


class ShareSafeBundle(BaseModel):
    """Whitelisted offline-shareable scene bundle emitted exclusively by ShareRedactor."""

    model_config = ConfigDict(frozen=True)

    schema_version: str = "2.0.0"
    plan_id: str | None = None
    theme_id: str
    group_title: str
    subtitle: str = ""
    epilogue: str = ""
    period_label: str
    period_mode: str = "stage"
    period_badge: str = "阶段回顾"
    status: str = "editing"
    frozen: bool
    source_imports_removed: bool = False
    version_pins: dict[str, Any] = Field(default_factory=dict)
    privacy_options: dict[str, Any] = Field(default_factory=dict)
    cards: list[dict[str, Any]] = Field(default_factory=list)
    personal_bundles: list[dict[str, Any]] = Field(default_factory=list)
    pinned_highlights: list[dict[str, Any]] = Field(default_factory=list)
    embedded_assets: dict[str, str] = Field(default_factory=dict)
    embedded_asset_bytes: int = 0
    privacy_warnings: list[str] = Field(default_factory=list)
    manual_copy_warnings: list[str] = Field(default_factory=list)
    ai_review_flags: list[str] = Field(default_factory=list)
    ai_sections: list[dict[str, Any]] = Field(default_factory=list)
    poster_summary: dict[str, Any] = Field(default_factory=dict)
    show_contents: bool = True
    show_personal_contents: bool = True


class ShareRedactor(Protocol):
    """Single redaction gate enforcing live privacy overrides even on frozen snapshots."""

    def build_scene_bundle(
        self,
        plan: dict[str, Any],
        snapshot: AnalysisSnapshot,
        live_privacy_policy: PrivacyPolicy,
    ) -> ShareSafeBundle: ...


class PreviewBindingRequest(BaseModel):
    """Canonical payload parameters covered by `preview_hash` before any AI dispatch."""

    model_config = ConfigDict(frozen=True)

    canonical_payload: dict[str, Any]
    model_id: str
    base_url: str
    asset_hashes: tuple[str, ...] = ()
    max_budget: float
    task_version: str = "1.0.0"


class PreviewBinder(Protocol):
    """Contract binding every AI outbound request to a user-confirmed preview_hash."""

    def compute_hash(self, req: PreviewBindingRequest) -> str: ...

    def verify(self, req: PreviewBindingRequest, confirmed_hash: str | None) -> str: ...


def compute_preview_hash(req: PreviewBindingRequest) -> str:
    """Deterministic SHA-256 preview_hash covering payload, model, URL, assets, budget, version."""
    canonical = json.dumps(req.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_preview_hash(req: PreviewBindingRequest, confirmed_hash: str | None) -> str:
    """Verify `confirmed_hash` matches `req`; raise UnverifiedAiDispatchError otherwise."""
    expected = compute_preview_hash(req)
    if not confirmed_hash or confirmed_hash != expected:
        raise UnverifiedAiDispatchError(
            "AI outbound dispatch rejected: preview_hash missing or mismatched",
            details={"expected_prefix": expected[:12]},
        )
    return expected


MetricFn = Callable[[MeasureContext], MetricResult[Any]]


class MetricRegistry:
    """Declarative metric plugin registry with static DAG and boundary validation."""

    def __init__(self) -> None:
        self._specs: dict[str, MetricSpec] = {}
        self._funcs: dict[str, MetricFn] = {}

    def register(self, spec: MetricSpec, fn: MetricFn) -> None:
        if spec.metric_id in self._specs:
            raise DomainError(f"Duplicate metric registration: {spec.metric_id}")
        if spec.min_sample < 0:
            raise DomainError(f"Metric {spec.metric_id} min_sample must be >= 0")
        self._specs[spec.metric_id] = spec
        self._funcs[spec.metric_id] = fn

    def list_specs(self) -> list[MetricSpec]:
        return list(self._specs.values())

    def validate(self) -> list[str]:
        """Validate DAG acyclicity, dependency existence, and Class-A/B isolation.

        Returns topological evaluation order.
        """
        return validate_metric_dag(list(self._specs.values()))


def validate_metric_dag(specs: Sequence[MetricSpec]) -> list[str]:
    """Statically verify metric DAG is acyclic, closed, and respects Class-A/B boundaries."""
    by_id = {s.metric_id: s for s in specs}
    for spec in specs:
        for dep_id in spec.depends_on:
            if dep_id not in by_id:
                raise DomainError(f"Metric {spec.metric_id} depends on unknown metric '{dep_id}'")
            dep_spec = by_id[dep_id]
            if spec.metric_class == MetricClass.FACT and dep_spec.metric_class != MetricClass.FACT:
                raise DomainError(
                    f"Class-A FACT metric {spec.metric_id} cannot depend on "
                    f"{dep_spec.metric_class.value} metric {dep_id}"
                )

    visiting: set[str] = set()
    visited: set[str] = set()
    order: list[str] = []

    def dfs(mid: str) -> None:
        if mid in visited:
            return
        if mid in visiting:
            raise DomainError(f"Cycle detected in metric DAG involving '{mid}'")
        visiting.add(mid)
        for dep_id in by_id[mid].depends_on:
            dfs(dep_id)
        visiting.remove(mid)
        visited.add(mid)
        order.append(mid)

    for mid in sorted(by_id.keys()):
        dfs(mid)
    return order
