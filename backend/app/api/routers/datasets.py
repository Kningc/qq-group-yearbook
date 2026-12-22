"""Dataset creation, summary, and privacy-safe message listing endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_import_service
from app.api.schemas.dto import (
    DatasetCreateRequest,
    DatasetDto,
    DatasetMessagesResponse,
    DatasetSummaryResponse,
    ImportCountsDto,
    MemberDto,
    PresentedMessageDto,
)
from app.domain.enums import DisplayMode
from app.domain.ids import DatasetId, GroupId, ImportId
from app.services.import_service import ImportService

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


@router.post("", response_model=DatasetDto)
def create_dataset(
    body: DatasetCreateRequest,
    service: Annotated[ImportService, Depends(get_import_service)],
) -> DatasetDto:
    ds = service.create_dataset(
        GroupId(body.group_id),
        body.name,
        [ImportId(i) for i in body.import_ids],
        start_ts_ms=body.start_ts_ms,
        end_ts_ms=body.end_ts_ms,
    )
    return DatasetDto(
        dataset_id=str(ds.dataset_id),
        group_id=str(ds.group_id),
        name=ds.name,
        import_ids=[str(i) for i in ds.import_ids],
        start_ts_ms=ds.start_ts_ms,
        end_ts_ms=ds.end_ts_ms,
        created_at_ms=ds.created_at_ms,
    )


@router.get("/{dataset_id}/summary", response_model=DatasetSummaryResponse)
def get_dataset_summary(
    dataset_id: str,
    service: Annotated[ImportService, Depends(get_import_service)],
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> DatasetSummaryResponse:
    summary = service.get_dataset_summary(DatasetId(dataset_id), mode=mode)
    ds = summary.dataset
    return DatasetSummaryResponse(
        dataset=DatasetDto(
            dataset_id=str(ds.dataset_id),
            group_id=str(ds.group_id),
            name=ds.name,
            import_ids=[str(i) for i in ds.import_ids],
            start_ts_ms=ds.start_ts_ms,
            end_ts_ms=ds.end_ts_ms,
            created_at_ms=ds.created_at_ms,
        ),
        counts=ImportCountsDto.model_validate(summary.counts.model_dump()),
        interaction_counts=summary.interaction_counts,
        members=[
            MemberDto(
                member_key=str(m.member_key),
                display_name=str(m.display_name),
                latest_title=m.latest_title,
                is_bot_candidate=m.is_bot_candidate,
                is_bot_confirmed=m.is_bot_confirmed,
                hide_in_share=m.hide_in_share,
                bot_signals=list(m.bot_signals),
            )
            for m in summary.members
        ],
    )


@router.get("/{dataset_id}/messages", response_model=DatasetMessagesResponse)
def list_dataset_messages(
    dataset_id: str,
    service: Annotated[ImportService, Depends(get_import_service)],
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetMessagesResponse:
    items = service.list_dataset_messages(
        DatasetId(dataset_id),
        mode=mode,
        limit=limit,
        offset=offset,
    )
    return DatasetMessagesResponse(
        dataset_id=dataset_id,
        mode=mode,
        items=[
            PresentedMessageDto(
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
            )
            for m in items
        ],
    )
