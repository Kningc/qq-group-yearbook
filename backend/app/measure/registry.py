"""Declarative metric plugin registry with startup static DAG & boundary validation."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.domain.contracts import validate_metric_dag
from app.domain.enums import EvidenceTier, MetricClass, MetricLayer
from app.domain.errors import DomainError
from app.domain.metrics import MetricResult, MetricSpec
from app.measure.context import AssetDiagnosticMeasureContext, FactMeasureContext

MetricCallable = Callable[[FactMeasureContext], MetricResult[Any]]
DiagnosticCallable = Callable[[AssetDiagnosticMeasureContext], MetricResult[Any]]


class MetricPluginRegistry:
    """Declarative registry storing MetricSpecs and pure computation functions."""

    def __init__(self) -> None:
        self._specs: dict[str, MetricSpec] = {}
        self._funcs: dict[str, Callable[..., MetricResult[Any]]] = {}

    def register(
        self,
        *,
        metric_id: str,
        domain: str,
        layer: MetricLayer = MetricLayer.L1,
        metric_class: MetricClass = MetricClass.FACT,
        depends_on: tuple[str, ...] = (),
        depends_on_bot_roster: bool = False,
        depends_on_lexicon: bool = False,
        required_fields: tuple[str, ...] = (),
        min_sample: int = 1,
        evidence_tier: EvidenceTier = EvidenceTier.RECORDED_FACT,
        supports_personal: bool = False,
        algorithm_version: str = "1.0.0",
    ) -> Callable[[Callable[..., MetricResult[Any]]], Callable[..., MetricResult[Any]]]:
        spec = MetricSpec(
            metric_id=metric_id,
            domain=domain,
            layer=layer,
            metric_class=metric_class,
            depends_on=depends_on,
            depends_on_bot_roster=depends_on_bot_roster,
            depends_on_lexicon=depends_on_lexicon,
            required_fields=required_fields,
            min_sample=min_sample,
            evidence_tier=evidence_tier,
            supports_personal=supports_personal,
            algorithm_version=algorithm_version,
        )

        def decorator(fn: Callable[..., MetricResult[Any]]) -> Callable[..., MetricResult[Any]]:
            self.add(spec, fn)
            return fn

        return decorator

    def add(self, spec: MetricSpec, fn: Callable[..., MetricResult[Any]]) -> None:
        if spec.metric_id in self._specs:
            raise DomainError(f"Duplicate metric registration: {spec.metric_id}")
        if spec.min_sample < 0:
            raise DomainError(f"Metric {spec.metric_id} min_sample must be >= 0")
        if spec.domain == "social" and not spec.depends_on_bot_roster:
            raise DomainError(
                f"Social metric {spec.metric_id} must declare depends_on_bot_roster=True"
            )
        self._specs[spec.metric_id] = spec
        self._funcs[spec.metric_id] = fn

    def get_spec(self, metric_id: str) -> MetricSpec:
        if metric_id not in self._specs:
            raise DomainError(f"Unknown metric: {metric_id}")
        return self._specs[metric_id]

    def get_func(self, metric_id: str) -> Callable[..., MetricResult[Any]]:
        if metric_id not in self._funcs:
            raise DomainError(f"Unknown metric function: {metric_id}")
        return self._funcs[metric_id]

    def list_specs(self, *, domain: str | None = None) -> list[MetricSpec]:
        specs = list(self._specs.values())
        if domain is not None:
            specs = [s for s in specs if s.domain == domain]
        return sorted(specs, key=lambda s: s.metric_id)

    def validate(self) -> list[str]:
        """Validate DAG acyclicity, closure, and Class-A/B isolation; return topological order."""
        return validate_metric_dag(list(self._specs.values()))

    def resolve_closure(self, target_ids: list[str]) -> list[str]:
        """Return topological evaluation order covering `target_ids` and transitive deps."""
        needed: set[str] = set()

        def collect(mid: str) -> None:
            if mid in needed:
                return
            spec = self.get_spec(mid)
            for dep_id in spec.depends_on:
                collect(dep_id)
            needed.add(mid)

        for mid in target_ids:
            collect(mid)

        full_order = self.validate()
        return [mid for mid in full_order if mid in needed]


DEFAULT_REGISTRY = MetricPluginRegistry()
register_metric = DEFAULT_REGISTRY.register
