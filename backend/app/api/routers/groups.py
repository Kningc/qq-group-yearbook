"""Group listing, import/dataset listing, member display-name & bot governance endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import (
    get_group_admin_service,
    get_import_service,
    get_workbench_service,
)
from app.api.schemas.ai_dto import GroupDeleteResponse
from app.api.schemas.dto import (
    DatasetDto,
    GroupDto,
    ImportRecordDto,
    MemberDto,
    MemberGovernancePatchRequest,
)
from app.api.schemas.workbench_dto import BotConfirmRequest, BotConfirmResponse
from app.domain.enums import DisplayMode
from app.domain.ids import GroupId, MemberKey
from app.services.group_admin_service import GroupAdminService
from app.services.import_service import ImportService
from app.services.models import PresentedMember
from app.services.workbench_service import WorkbenchService

router = APIRouter(prefix="/api/groups", tags=["groups"])


def _to_member_dto(m: PresentedMember) -> MemberDto:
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


@router.get("", response_model=list[GroupDto])
def list_groups(
    service: Annotated[ImportService, Depends(get_import_service)],
) -> list[GroupDto]:
    return [GroupDto.model_validate(g.model_dump()) for g in service.list_groups()]


@router.delete("/{group_id}", response_model=GroupDeleteResponse)
def delete_group(
    group_id: str,
    service: Annotated[GroupAdminService, Depends(get_group_admin_service)],
    delete_frozen_plans: Annotated[bool, Query()] = False,
) -> GroupDeleteResponse:
    removed = service.delete_group(GroupId(group_id), delete_frozen_plans=delete_frozen_plans)
    return GroupDeleteResponse(deleted=True, frozen_reports_deleted=removed)


@router.get("/{group_id}/imports", response_model=list[ImportRecordDto])
def list_group_imports(
    group_id: str,
    service: Annotated[ImportService, Depends(get_import_service)],
) -> list[ImportRecordDto]:
    return [
        ImportRecordDto.model_validate(imp.model_dump())
        for imp in service.list_imports(GroupId(group_id))
    ]


@router.get("/{group_id}/datasets", response_model=list[DatasetDto])
def list_group_datasets(
    group_id: str,
    service: Annotated[ImportService, Depends(get_import_service)],
) -> list[DatasetDto]:
    return [
        DatasetDto(
            dataset_id=str(ds.dataset_id),
            group_id=str(ds.group_id),
            name=ds.name,
            import_ids=[str(i) for i in ds.import_ids],
            start_ts_ms=ds.start_ts_ms,
            end_ts_ms=ds.end_ts_ms,
            created_at_ms=ds.created_at_ms,
        )
        for ds in service.list_datasets(GroupId(group_id))
    ]


@router.get("/{group_id}/members", response_model=list[MemberDto])
def list_group_members(
    group_id: str,
    service: Annotated[ImportService, Depends(get_import_service)],
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> list[MemberDto]:
    return [_to_member_dto(m) for m in service.list_group_members(GroupId(group_id), mode=mode)]


@router.patch("/{group_id}/members/{member_key}", response_model=MemberDto)
def patch_member_governance(
    group_id: str,
    member_key: str,
    body: MemberGovernancePatchRequest,
    service: Annotated[ImportService, Depends(get_import_service)],
) -> MemberDto:
    updated = service.update_member_governance(
        GroupId(group_id),
        MemberKey(member_key),
        custom_display_name=body.custom_display_name,
        clear_custom_display_name=body.clear_custom_display_name,
        hide_in_share=body.hide_in_share,
        is_bot_confirmed=body.is_bot_confirmed,
    )
    return _to_member_dto(updated)


@router.post("/{group_id}/bots/confirm", response_model=BotConfirmResponse)
def confirm_bots(
    group_id: str,
    body: BotConfirmRequest,
    workbench: Annotated[WorkbenchService, Depends(get_workbench_service)],
) -> BotConfirmResponse:
    mapping = {MemberKey(item.member_key): item.is_bot_confirmed for item in body.confirmations}
    members, invalidated = workbench.confirm_bots(GroupId(group_id), mapping)
    return BotConfirmResponse(
        group_id=group_id,
        invalidated_cache_entries=invalidated,
        members=[_to_member_dto(m) for m in members],
    )
