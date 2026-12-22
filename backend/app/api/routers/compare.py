"""M4 HTTP routes: two-period change explanation, evidence drilldown, dataset comparison."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_compare_service
from app.api.routers.lexicon_memory import _member_dto, _msg_dto
from app.api.schemas.dto import MemberDto
from app.api.schemas.m4_compare_dto import (
    BucketAttributionDto,
    ChangeExplanationDto,
    ComparabilityCheckDto,
    CompareDatasetsRequest,
    CompareDatasetsResponse,
    CompareEvidenceRequest,
    CompareEvidenceResponse,
    ComparePeriodsRequest,
    ComparePeriodsResponse,
    CompositionDeltaDto,
    MetricDeltaDto,
    PeriodOptionsResponse,
    PeriodSideDto,
)
from app.domain.enums import InteractionScope
from app.domain.ids import DatasetId
from app.services.compare_service import CompareService, EvidenceSelector

router = APIRouter(prefix="/api/compare", tags=["m4_compare"])

CompareDep = Annotated[CompareService, Depends(get_compare_service)]


def _explanation_dto(source: object, members: dict[str, MemberDto]) -> ChangeExplanationDto:
    dto = ChangeExplanationDto.model_validate(source)
    for dec in (dto.total, dto.per_capita):
        for group in dec.groups if dec is not None else ():
            for item in group.top_members:
                item.display_name = members[item.member_key].display_name
    return dto


@router.get("/periods/options", response_model=PeriodOptionsResponse)
def get_period_options(
    service: CompareDep,
    dataset_id: Annotated[str, Query()],
    timezone: Annotated[str | None, Query()] = None,
) -> PeriodOptionsResponse:
    return PeriodOptionsResponse.model_validate(
        service.get_period_options(DatasetId(dataset_id), timezone=timezone)
    )


@router.post("/periods", response_model=ComparePeriodsResponse)
def compare_periods(body: ComparePeriodsRequest, service: CompareDep) -> ComparePeriodsResponse:
    custom = None
    if body.period_a is not None and body.period_b is not None:
        custom = (
            (body.period_a.start_date, body.period_a.end_date),
            (body.period_b.start_date, body.period_b.end_date),
        )
    res = service.compare_periods(
        DatasetId(body.dataset_id),
        preset=body.preset,
        anchor=body.anchor,
        custom=custom,
        interaction_scope=InteractionScope(body.interaction_scope),
        timezone=body.timezone,
    )
    members = {k: _member_dto(v) for k, v in res.members.items()}
    return ComparePeriodsResponse(
        algorithm_version=res.algorithm_version,
        dataset_id=res.dataset_id,
        preset=body.preset,
        interaction_scope=res.interaction_scope,
        timezone=res.timezone,
        period_a=PeriodSideDto.model_validate(res.period_a),
        period_b=PeriodSideDto.model_validate(res.period_b),
        checks=[ComparabilityCheckDto.model_validate(c) for c in res.checks],
        metrics=[MetricDeltaDto.model_validate(m) for m in res.metrics],
        composition=[CompositionDeltaDto.model_validate(c) for c in res.composition],
        hours=BucketAttributionDto.model_validate(res.hours),
        weekdays=BucketAttributionDto.model_validate(res.weekdays),
        explanation=_explanation_dto(res.explanation, members),
        members=members,
    )


@router.post("/evidence", response_model=CompareEvidenceResponse)
def list_compare_evidence(
    body: CompareEvidenceRequest, service: CompareDep
) -> CompareEvidenceResponse:
    """Original messages behind a reported count (same predicates, therefore same total)."""
    res = service.list_evidence(
        DatasetId(body.dataset_id),
        EvidenceSelector(
            member_key=body.member_key,
            hour=body.hour,
            weekday=body.weekday,
            term=body.term,
            pair=body.pair,
        ),
        start_ts_ms=body.start_ts_ms,
        end_ts_ms=body.end_ts_ms,
        interaction_scope=InteractionScope(body.interaction_scope),
        timezone=body.timezone,
        limit=body.limit,
        offset=body.offset,
    )
    return CompareEvidenceResponse(
        dataset_id=res.dataset_id, total=res.total, items=[_msg_dto(m) for m in res.items]
    )


@router.post("/datasets", response_model=CompareDatasetsResponse)
def compare_datasets(body: CompareDatasetsRequest, service: CompareDep) -> CompareDatasetsResponse:
    """Group-level aggregates of two datasets; members are never matched across groups."""
    return CompareDatasetsResponse.model_validate(
        service.compare_datasets(
            DatasetId(body.dataset_a),
            DatasetId(body.dataset_b),
            interaction_scope=InteractionScope(body.interaction_scope),
            timezone=body.timezone,
        )
    )
