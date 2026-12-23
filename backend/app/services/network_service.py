"""Application service for three-scope networks, relationship evolution, & pair compare."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.composite.evolution import (
    EvolutionResult,
    compute_pair_comparison_stats,
    compute_relationship_evolution,
)
from app.domain.enums import AvailabilityStatus, DisplayMode, InteractionScope
from app.domain.errors import NotFoundError
from app.domain.ids import DatasetId, MemberKey
from app.governance.identity import IdentityPresenter
from app.measure.context import MeasureFilter
from app.measure.dag import MeasureEngine
from app.nlp.lexicon_rules import compile_lexicon_rules
from app.nlp.tokenizer import tokenize_for_analysis
from app.services.dataset_presenter import present_member, present_messages
from app.services.models import PresentedMember, PresentedMessage
from app.services.workbench_service import clamp_dataset_window
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.lexicon import SqliteLexiconRepository


@dataclass(frozen=True)
class PresentedNetworkView:
    """Full-graph metrics (invariant under min_weight) + filtered view edges + safe member map."""

    dataset_id: str
    scope: InteractionScope
    layer: str
    min_weight: float
    availability: AvailabilityStatus
    diagnostic_reason: str | None
    partition: dict[str, int]
    reconciliation_ok: bool
    summary: dict[str, Any]
    nodes: list[dict[str, Any]]
    communities: list[dict[str, Any]]
    bridge_members: list[dict[str, Any]]
    view_edges: list[dict[str, Any]]
    total_layer_edges: int
    members: dict[str, PresentedMember]


@dataclass(frozen=True)
class PresentedEvolutionView:
    dataset_id: str
    evolution: EvolutionResult
    members: dict[str, PresentedMember]


@dataclass(frozen=True)
class PresentedPairComparison:
    dataset_id: str
    scope: InteractionScope
    stats: dict[str, Any]
    representative_messages: list[PresentedMessage]
    members: dict[str, PresentedMember]


class NetworkEvolutionService:
    """Protocol-agnostic service respecting import_ids, scope, and IdentityPresenter."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        dataset_repo: SqliteDatasetRepository,
        lexicon_repo: SqliteLexiconRepository,
        measure_engine: MeasureEngine,
    ) -> None:
        self._group_repo = group_repo
        self._dataset_repo = dataset_repo
        self._lexicon_repo = lexicon_repo
        self._measure_engine = measure_engine

    def get_network(
        self,
        dataset_id: DatasetId,
        *,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        layer: str = "merged",
        min_weight: float = 1.0,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedNetworkView:
        """Return full-graph metrics (never altered by min_weight) + filtered view edges."""
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group(ds.group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")

        eff_filter = MeasureFilter(
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            interaction_scope=interaction_scope,
            timezone=timezone or group.timezone,
        )
        clamped = clamp_dataset_window(ds, eff_filter)
        view = self._dataset_repo.open_view_for_dataset(clamped)
        active_lex = tuple(self._lexicon_repo.list_rules(ds.group_id, active_only=True))

        metric_ids = ["social.network"]
        if layer == "lexical_sim":
            metric_ids.append("social.lexical_sim")

        evaluated = self._measure_engine.evaluate(
            view,
            group,
            metric_ids=metric_ids,
            filters=eff_filter,
            lexicon_rules=active_lex,
            use_cache=True,
        )
        net_res = evaluated["social.network"].result
        data = net_res.data or {}
        layers_map: dict[str, list[dict[str, Any]]] = dict(data.get("layers", {}))
        if layer == "lexical_sim" and "social.lexical_sim" in evaluated:
            lex_data = evaluated["social.lexical_sim"].result.data or {}
            layers_map["lexical_sim"] = list(lex_data.get("edges", []))
        chosen_layer = layer if layer in layers_map else "merged"
        raw_edges = layers_map.get(chosen_layer, [])
        filtered_edges = [e for e in raw_edges if float(e.get("weight", 0.0)) >= min_weight]

        members = view.list_members()
        presenter = IdentityPresenter(members)
        member_map = {str(m.member_key): present_member(m, presenter, mode) for m in members}

        return PresentedNetworkView(
            dataset_id=str(dataset_id),
            scope=interaction_scope,
            layer=chosen_layer,
            min_weight=min_weight,
            availability=net_res.availability,
            diagnostic_reason=net_res.diagnostic_reason,
            partition=dict(data.get("partition", {})),
            reconciliation_ok=bool(data.get("reconciliation_ok", True)),
            summary=dict(data.get("summary", {})),
            nodes=list(data.get("nodes", [])),
            communities=list(data.get("communities", [])),
            bridge_members=list(data.get("bridge_members", [])),
            view_edges=filtered_edges,
            total_layer_edges=len(raw_edges),
            members=member_map,
        )

    def get_evolution(
        self,
        dataset_id: DatasetId,
        *,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedEvolutionView:
        """Compute monthly or sliding-window relationship evolution."""
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group(ds.group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")

        eff_filter = MeasureFilter(
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            interaction_scope=interaction_scope,
            timezone=timezone or group.timezone,
        )
        clamped = clamp_dataset_window(ds, eff_filter)
        view = self._dataset_repo.open_view_for_dataset(clamped)
        valid_msgs = [m for m in view.iter_messages() if m.is_valid]
        edges = list(view.iter_interactions(interaction_scope))
        members = view.list_members()
        confirmed_bots = {str(m.member_key) for m in members if m.is_bot_confirmed}

        evo = compute_relationship_evolution(
            valid_msgs,
            edges,
            scope=interaction_scope.value,
            confirmed_bots=confirmed_bots,
            timezone=eff_filter.timezone,
        )
        presenter = IdentityPresenter(members)
        member_map = {str(m.member_key): present_member(m, presenter, mode) for m in members}
        return PresentedEvolutionView(
            dataset_id=str(dataset_id),
            evolution=evo,
            members=member_map,
        )

    def get_pair_comparison(
        self,
        dataset_id: DatasetId,
        member_a: MemberKey,
        member_b: MemberKey,
        *,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        limit: int = 30,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedPairComparison:
        """Return bidirectional @/reply stats, latencies, shared topics, and safe messages."""
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group(ds.group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")

        eff_filter = MeasureFilter(
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            interaction_scope=interaction_scope,
            timezone=timezone or group.timezone,
        )
        clamped = clamp_dataset_window(ds, eff_filter)
        view = self._dataset_repo.open_view_for_dataset(clamped)
        valid_msgs = [m for m in view.iter_messages() if m.is_valid]
        edges = list(view.iter_interactions(interaction_scope))
        members = view.list_members()

        compiled = compile_lexicon_rules(
            self._lexicon_repo.list_rules(ds.group_id, active_only=True),
            member_names=view.list_member_names(),
        )
        tokens_per_msg = [
            tokenize_for_analysis(m.clean_text, compiled)
            if (m.has_analyzable_text and str(m.member_key) in {str(member_a), str(member_b)})
            else []
            for m in valid_msgs
        ]

        stats = compute_pair_comparison_stats(
            str(member_a), str(member_b), valid_msgs, tokens_per_msg, edges
        )
        msg_by_id = {str(m.msg_id): m for m in valid_msgs}
        selected_ids = list(dict.fromkeys(stats["interaction_msg_ids"]))[:limit]
        rep_canonical = [msg_by_id[mid] for mid in selected_ids if mid in msg_by_id]
        rep_presented = present_messages(view, rep_canonical, members=members, mode=mode)

        presenter = IdentityPresenter(members)
        member_map = {str(m.member_key): present_member(m, presenter, mode) for m in members}
        return PresentedPairComparison(
            dataset_id=str(dataset_id),
            scope=interaction_scope,
            stats=stats,
            representative_messages=rep_presented,
            members=member_map,
        )
