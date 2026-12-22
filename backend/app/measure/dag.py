"""Measure DAG scheduler integrating Zstd caching, isolation contexts, and compute_status."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Protocol

from app.domain.entities import Group, LexiconRule
from app.domain.enums import AvailabilityStatus, ComputeStatus, MetricClass, MetricLayer
from app.domain.ids import DatasetId, GroupId
from app.domain.metrics import MetricResult, MetricSpec
from app.domain.ports import AssetResolver, DatasetView
from app.measure.context import (
    AssetDiagnosticMeasureContext,
    FactMeasureContext,
    MeasureFilter,
    _SharedRunData,
)
from app.measure.registry import MetricPluginRegistry


class MetricCachePort(Protocol):
    """Protocol abstracting Zstd derived metric cache for MeasureEngine."""

    def get(self, key_spec: Any) -> MetricResult[Any] | None: ...

    def put(self, key_spec: Any, result: MetricResult[Any]) -> None: ...


@dataclass(frozen=True)
class CacheLookupSpec:
    """Protocol-friendly cache key payload mirrored by SqliteMetricCache.CacheKeySpec."""

    group_id: GroupId
    dataset_id: DatasetId
    metric_id: str
    scope: str
    depends_on_bot_roster: bool
    depends_on_lexicon: bool
    layer: MetricLayer
    dataset_scope_hash: str
    algorithm_version: str
    lexicon_version: int
    bot_roster_version: int
    timezone: str
    filter_hash: str

    def digest(self) -> str:
        eff_lex = self.lexicon_version if self.depends_on_lexicon else 0
        eff_bot = (
            self.bot_roster_version if (self.depends_on_bot_roster or self.scope != "all") else 0
        )
        payload = {
            "dataset_id": str(self.dataset_id),
            "metric_id": self.metric_id,
            "scope": self.scope,
            "dataset_scope_hash": self.dataset_scope_hash,
            "algorithm_version": self.algorithm_version,
            "lexicon_version": eff_lex,
            "bot_roster_version": eff_bot,
            "timezone": self.timezone,
            "filter_hash": self.filter_hash,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()


@dataclass(frozen=True)
class EvaluatedMetric:
    """MetricResult paired with spec metadata, compute_status, and cache provenance."""

    spec: MetricSpec
    result: MetricResult[Any]
    compute_status: ComputeStatus
    cache_hit: bool


def compute_dataset_scope_hash(dataset_view: DatasetView) -> str:
    ds = dataset_view.dataset
    payload = {
        "group_id": str(ds.group_id),
        "import_ids": sorted(str(i) for i in ds.import_ids),
        "start_ts_ms": ds.start_ts_ms,
        "end_ts_ms": ds.end_ts_ms,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]


class MeasureEngine:
    """Topologically executes declared metrics with Class-A/B isolation and Zstd caching."""

    def __init__(
        self,
        registry: MetricPluginRegistry,
        cache: MetricCachePort | None = None,
    ) -> None:
        self._registry = registry
        self._registry.validate()
        self._cache = cache

    @property
    def registry(self) -> MetricPluginRegistry:
        return self._registry

    def evaluate(
        self,
        dataset_view: DatasetView,
        group: Group,
        *,
        metric_ids: list[str] | None = None,
        domain: str | None = None,
        filters: MeasureFilter | None = None,
        asset_resolver: AssetResolver | None = None,
        import_diagnostics: dict[str, Any] | None = None,
        lexicon_rules: tuple[LexiconRule, ...] = (),
        use_cache: bool = True,
    ) -> dict[str, EvaluatedMetric]:
        """Compute requested metrics (or domain, or all L1) with DAG dependency resolution."""
        eff_filters = filters or MeasureFilter(timezone=group.timezone)
        if metric_ids is not None:
            requested = list(metric_ids)
        elif domain is not None:
            requested = [s.metric_id for s in self._registry.list_specs(domain=domain)]
        else:
            requested = [
                s.metric_id
                for s in self._registry.list_specs()
                if s.layer == MetricLayer.L1
                and (s.metric_class == MetricClass.FACT or asset_resolver is not None)
            ]

        eval_order = self._registry.resolve_closure(requested)
        scope_hash = compute_dataset_scope_hash(dataset_view)
        filter_hash = eff_filters.filter_hash()
        shared = _SharedRunData(
            dataset_view=dataset_view,
            group=group,
            filters=eff_filters,
            import_diagnostics=import_diagnostics or {},
            lexicon_rules=lexicon_rules,
        )

        computed_results: dict[str, MetricResult[Any]] = {}
        evaluated: dict[str, EvaluatedMetric] = {}

        for mid in eval_order:
            spec = self._registry.get_spec(mid)
            is_class_b = spec.metric_class == MetricClass.ASSET_AVAILABILITY
            scope_key = eff_filters.interaction_scope.value if spec.depends_on_bot_roster else "all"

            key_spec = CacheLookupSpec(
                group_id=group.group_id,
                dataset_id=dataset_view.dataset.dataset_id,
                metric_id=mid,
                scope=scope_key,
                depends_on_bot_roster=spec.depends_on_bot_roster,
                depends_on_lexicon=spec.depends_on_lexicon,
                layer=spec.layer,
                dataset_scope_hash=scope_hash,
                algorithm_version=spec.algorithm_version,
                lexicon_version=group.lexicon_version,
                bot_roster_version=group.bot_roster_version,
                timezone=eff_filters.timezone,
                filter_hash=filter_hash,
            )

            # Class-B local asset metrics NEVER read/write A-class derived cache (always live!)
            if use_cache and self._cache is not None and not is_class_b:
                cached = self._cache.get(key_spec)
                if cached is not None:
                    computed_results[mid] = cached
                    evaluated[mid] = EvaluatedMetric(
                        spec=spec,
                        result=cached,
                        compute_status=ComputeStatus.SUCCEEDED,
                        cache_hit=True,
                    )
                    continue

            if is_class_b:
                if asset_resolver is None:
                    res: MetricResult[Any] = MetricResult(
                        metric_id=mid,
                        availability=AvailabilityStatus.NOT_COMPUTED,
                        diagnostic_reason="未提供本地资源解析器",
                    )
                    computed_results[mid] = res
                    evaluated[mid] = EvaluatedMetric(
                        spec=spec,
                        result=res,
                        compute_status=ComputeStatus.SUCCEEDED,
                        cache_hit=False,
                    )
                    continue
                ctx: FactMeasureContext = AssetDiagnosticMeasureContext(
                    shared=shared,
                    deps=computed_results,
                    asset_resolver=asset_resolver,
                )
            else:
                ctx = FactMeasureContext(shared=shared, deps=computed_results)

            fn = self._registry.get_func(mid)
            res = fn(ctx)
            computed_results[mid] = res
            if use_cache and self._cache is not None and not is_class_b:
                self._cache.put(key_spec, res)

            evaluated[mid] = EvaluatedMetric(
                spec=spec,
                result=res,
                compute_status=ComputeStatus.SUCCEEDED,
                cache_hit=False,
            )

        return {mid: evaluated[mid] for mid in requested if mid in evaluated}
