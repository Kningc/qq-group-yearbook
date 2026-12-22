"""M2.2 HTTP routes: three-scope network graph, monthly evolution, and two-member pair compare."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_network_service
from app.api.routers.lexicon_memory import _member_dto, _msg_dto
from app.api.schemas.m2_network_dto import (
    NetworkEvolutionResponse,
    NetworkViewResponse,
    PairComparisonResponse,
)
from app.domain.enums import DisplayMode, InteractionScope
from app.domain.ids import DatasetId, MemberKey
from app.services.network_service import NetworkEvolutionService

router = APIRouter(prefix="/api/datasets", tags=["m2_network"])


@router.get("/{dataset_id}/network", response_model=NetworkViewResponse)
def get_dataset_network(
    dataset_id: str,
    service: Annotated[NetworkEvolutionService, Depends(get_network_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    layer: Annotated[str, Query()] = "merged",
    min_weight: Annotated[float, Query(ge=0.0)] = 1.0,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> NetworkViewResponse:
    res = service.get_network(
        DatasetId(dataset_id),
        interaction_scope=interaction_scope,
        layer=layer,
        min_weight=min_weight,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        timezone=timezone,
        mode=mode,
    )
    return NetworkViewResponse(
        dataset_id=res.dataset_id,
        scope=res.scope,
        layer=res.layer,
        min_weight=res.min_weight,
        availability=res.availability,
        diagnostic_reason=res.diagnostic_reason,
        partition=res.partition,
        reconciliation_ok=res.reconciliation_ok,
        summary=res.summary,
        nodes=res.nodes,
        communities=res.communities,
        bridge_members=res.bridge_members,
        view_edges=res.view_edges,
        total_layer_edges=res.total_layer_edges,
        members={k: _member_dto(v) for k, v in res.members.items()},
    )


@router.get("/{dataset_id}/network/evolution", response_model=NetworkEvolutionResponse)
def get_dataset_network_evolution(
    dataset_id: str,
    service: Annotated[NetworkEvolutionService, Depends(get_network_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> NetworkEvolutionResponse:
    res = service.get_evolution(
        DatasetId(dataset_id),
        interaction_scope=interaction_scope,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        timezone=timezone,
        mode=mode,
    )
    evo = res.evolution
    return NetworkEvolutionResponse(
        dataset_id=res.dataset_id,
        availability=evo.availability,
        granularity=evo.granularity,
        scope=evo.scope,
        touched_months=evo.touched_months,
        complete_months=evo.complete_months,
        window_days=evo.window_days,
        excluded_partial_days=evo.excluded_partial_days,
        periods=evo.periods,
        core_trajectories=evo.core_trajectories,
        pair_trajectories=evo.pair_trajectories,
        diagnostic_reason=evo.diagnostic_reason,
        members={k: _member_dto(v) for k, v in res.members.items()},
    )


@router.get("/{dataset_id}/pairs/{member_a}/{member_b}", response_model=PairComparisonResponse)
def get_pair_comparison(
    dataset_id: str,
    member_a: str,
    member_b: str,
    service: Annotated[NetworkEvolutionService, Depends(get_network_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> PairComparisonResponse:
    res = service.get_pair_comparison(
        DatasetId(dataset_id),
        MemberKey(member_a),
        MemberKey(member_b),
        interaction_scope=interaction_scope,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        timezone=timezone,
        limit=limit,
        mode=mode,
    )
    st = res.stats
    return PairComparisonResponse(
        dataset_id=res.dataset_id,
        scope=res.scope,
        member_a=str(st["member_a"]),
        member_b=str(st["member_b"]),
        total_interactions=int(st["total_interactions"]),
        a_to_b=dict(st["a_to_b"]),
        b_to_a=dict(st["b_to_a"]),
        reciprocity_balance=float(st["reciprocity_balance"]),
        direction_diff=int(st["direction_diff"]),
        latency_a_replies_b=dict(st["latency_a_replies_b"]),
        latency_b_replies_a=dict(st["latency_b_replies_a"]),
        shared_topics=list(st["shared_topics"]),
        representative_messages=[_msg_dto(m) for m in res.representative_messages],
        members={k: _member_dto(v) for k, v in res.members.items()},
    )
