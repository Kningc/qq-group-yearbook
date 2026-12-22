"""Workbench L1 metrics, QA diagnostics, three-tier search, context, and offline HTML preview."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse

from app.api.deps import get_workbench_service
from app.api.schemas.dto import MemberDto, PresentedMessageDto
from app.api.schemas.workbench_dto import (
    DatasetMetricsResponse,
    DatasetSearchResponse,
    MessageContextResponse,
    MetricEnvelopeDto,
    PreviewSceneBundleDto,
    SearchTermPlanDto,
)
from app.domain.enums import DisplayMode, InteractionScope
from app.domain.ids import DatasetId, MsgId
from app.services.models import PresentedMember, PresentedMessage
from app.services.workbench_service import WorkbenchService

router = APIRouter(prefix="/api/datasets", tags=["workbench"])


def _member_dto(m: PresentedMember) -> MemberDto:
    return MemberDto(
        member_key=str(m.member_key),
        display_name=str(m.display_name),
        latest_group_card=m.latest_group_card,
        latest_nickname=m.latest_nickname,
        custom_display_name=m.custom_display_name,
        latest_title=m.latest_title,
        is_bot_candidate=m.is_bot_candidate,
        is_bot_confirmed=m.is_bot_confirmed,
        hide_in_share=m.hide_in_share,
        bot_signals=list(m.bot_signals),
        bot_reasons=list(m.bot_reasons),
    )


def _msg_dto(m: PresentedMessage) -> PresentedMessageDto:
    return PresentedMessageDto(
        msg_id=m.msg_id,
        ts_ms=m.ts_ms,
        seq_raw=m.seq_raw,
        member_key=str(m.member_key),
        sender_display_name=str(m.sender_display_name),
        rendered_text=m.rendered_text,
        clean_text=m.clean_text,
        is_valid=m.is_valid,
        is_system=m.is_system,
        is_recalled=m.is_recalled,
        reply_to_msg_id=m.reply_to_msg_id,
        element_types=list(m.element_types),
    )


@router.get("/{dataset_id}/metrics/{domain}", response_model=DatasetMetricsResponse)
def get_dataset_metrics(
    dataset_id: str,
    domain: str,
    workbench: Annotated[WorkbenchService, Depends(get_workbench_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    member_key: Annotated[list[str] | None, Query()] = None,
    elem_type: Annotated[list[str] | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    include_local_assets: Annotated[bool, Query()] = True,
) -> DatasetMetricsResponse:
    evaluated, members = workbench.evaluate_domain_metrics(
        DatasetId(dataset_id),
        domain=domain,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        member_keys=member_key,
        elem_types=elem_type,
        interaction_scope=interaction_scope,
        timezone=timezone,
        include_local_assets=include_local_assets,
    )
    return DatasetMetricsResponse(
        dataset_id=dataset_id,
        domain=domain,
        metrics={
            mid: MetricEnvelopeDto(
                metric_id=ev.spec.metric_id,
                domain=ev.spec.domain,
                layer=ev.spec.layer,
                metric_class=ev.spec.metric_class,
                evidence_tier=ev.spec.evidence_tier,
                compute_status=ev.compute_status,
                availability=ev.result.availability,
                cache_hit=ev.cache_hit,
                data=ev.result.data if isinstance(ev.result.data, dict) else None,
                denominators=ev.result.denominators,
                coverage_ratio=ev.result.coverage_ratio,
                tie_break_rule=ev.result.tie_break_rule,
                diagnostic_reason=ev.result.diagnostic_reason,
            )
            for mid, ev in evaluated.items()
        },
        members={mk: _member_dto(m) for mk, m in members.items()},
    )


@router.get("/{dataset_id}/qa", response_model=DatasetMetricsResponse)
def get_dataset_qa(
    dataset_id: str,
    workbench: Annotated[WorkbenchService, Depends(get_workbench_service)],
    timezone: Annotated[str | None, Query()] = None,
) -> DatasetMetricsResponse:
    evaluated, members = workbench.evaluate_domain_metrics(
        DatasetId(dataset_id),
        metric_ids=["group.overview", "qa.diagnostics", "qa.local_assets"],
        timezone=timezone,
        include_local_assets=True,
    )
    return DatasetMetricsResponse(
        dataset_id=dataset_id,
        domain="qa",
        metrics={
            mid: MetricEnvelopeDto(
                metric_id=ev.spec.metric_id,
                domain=ev.spec.domain,
                layer=ev.spec.layer,
                metric_class=ev.spec.metric_class,
                evidence_tier=ev.spec.evidence_tier,
                compute_status=ev.compute_status,
                availability=ev.result.availability,
                cache_hit=ev.cache_hit,
                data=ev.result.data if isinstance(ev.result.data, dict) else None,
                denominators=ev.result.denominators,
                coverage_ratio=ev.result.coverage_ratio,
                tie_break_rule=ev.result.tie_break_rule,
                diagnostic_reason=ev.result.diagnostic_reason,
            )
            for mid, ev in evaluated.items()
        },
        members={mk: _member_dto(m) for mk, m in members.items()},
    )


@router.get("/{dataset_id}/search", response_model=DatasetSearchResponse)
def search_dataset_messages(
    dataset_id: str,
    workbench: Annotated[WorkbenchService, Depends(get_workbench_service)],
    q: Annotated[str, Query()] = "",
    member_key: Annotated[list[str] | None, Query()] = None,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    elem_type: Annotated[list[str] | None, Query()] = None,
    has_image: Annotated[bool | None, Query()] = None,
    has_reply: Annotated[bool | None, Query()] = None,
    has_file: Annotated[bool | None, Query()] = None,
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    include_invalid: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> DatasetSearchResponse:
    res = workbench.search_dataset(
        DatasetId(dataset_id),
        query=q,
        member_keys=member_key,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        elem_types=elem_type,
        has_image=has_image,
        has_reply=has_reply,
        has_file=has_file,
        interaction_scope=interaction_scope,
        include_invalid=include_invalid,
        limit=limit,
        offset=offset,
        mode=mode,
    )
    return DatasetSearchResponse(
        dataset_id=res.dataset_id,
        total=res.total,
        elapsed_ms=res.elapsed_ms,
        query_plan=[SearchTermPlanDto.model_validate(p) for p in res.query_plan],
        items=[_msg_dto(m) for m in res.items],
    )


@router.get("/{dataset_id}/messages/{msg_id}/context", response_model=MessageContextResponse)
def get_message_context(
    dataset_id: str,
    msg_id: str,
    workbench: Annotated[WorkbenchService, Depends(get_workbench_service)],
    before: Annotated[int, Query(ge=0, le=50)] = 10,
    after: Annotated[int, Query(ge=0, le=50)] = 10,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> MessageContextResponse:
    ctx = workbench.get_message_context(
        DatasetId(dataset_id),
        MsgId(msg_id),
        before=before,
        after=after,
        mode=mode,
    )
    return MessageContextResponse(
        dataset_id=ctx.dataset_id,
        target_msg_id=ctx.target_msg_id,
        target_index=ctx.target_index,
        items=[_msg_dto(m) for m in ctx.items],
    )


@router.get("/{dataset_id}/preview/bundle", response_model=PreviewSceneBundleDto)
def get_preview_bundle(
    dataset_id: str,
    workbench: Annotated[WorkbenchService, Depends(get_workbench_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    timezone: Annotated[str | None, Query()] = None,
    theme_id: Annotated[str, Query()] = "yearbook",
) -> PreviewSceneBundleDto:
    bundle = workbench.build_preview_bundle(
        DatasetId(dataset_id),
        interaction_scope=interaction_scope,
        timezone=timezone,
        theme_id=theme_id,
    )
    return PreviewSceneBundleDto(
        schemaVersion=bundle.schema_version,
        themeId=bundle.theme_id,
        groupTitle=bundle.group_title,
        periodLabel=bundle.period_label,
        frozen=bundle.frozen,
        cards=bundle.cards,
        privacyWarnings=bundle.privacy_warnings,
    )


@router.get("/{dataset_id}/preview/html", response_class=HTMLResponse)
def export_preview_html(
    dataset_id: str,
    workbench: Annotated[WorkbenchService, Depends(get_workbench_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    timezone: Annotated[str | None, Query()] = None,
    theme_id: Annotated[str, Query()] = "yearbook",
) -> HTMLResponse:
    html_doc = workbench.export_preview_html(
        DatasetId(dataset_id),
        interaction_scope=interaction_scope,
        timezone=timezone,
        theme_id=theme_id,
    )
    return HTMLResponse(content=html_doc, media_type="text/html; charset=utf-8")
