"""HTTP routes: group lexicon governance, memory archaeology, and pinned highlights."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_lexicon_memory_service
from app.api.schemas.dto import MemberDto, PresentedMessageDto
from app.api.schemas.lexicon_memory_dto import (
    LexiconHistoryDto,
    LexiconMutationResponse,
    LexiconRuleCreateRequest,
    LexiconRuleDto,
    LexiconStateResponse,
    MemoryArchaeologyResponse,
    MemoryPeakNodeDto,
    PinHighlightCreateRequest,
    PinHighlightDto,
)
from app.domain.entities import LexiconHistoryEntry, LexiconRule, PinnedHighlight
from app.domain.enums import DisplayMode, InteractionScope
from app.domain.ids import DatasetId, GroupId
from app.services.lexicon_memory_service import LexiconApplyResult, LexiconMemoryService
from app.services.models import PresentedMember, PresentedMessage

router = APIRouter(tags=["lexicon_memory"])


def _rule_dto(r: LexiconRule) -> LexiconRuleDto:
    return LexiconRuleDto(
        rule_id=r.rule_id,
        group_id=str(r.group_id),
        rule_type=r.rule_type,
        source_term=r.source_term,
        target_terms=list(r.target_terms),
        canonical_term=r.canonical_term,
        active=r.active,
        version_added=r.version_added,
        created_at_ms=r.created_at_ms,
    )


def _hist_dto(h: LexiconHistoryEntry) -> LexiconHistoryDto:
    return LexiconHistoryDto(
        history_id=h.history_id,
        group_id=str(h.group_id),
        action=h.action,
        rule_id=h.rule_id,
        rule_type=h.rule_type,
        source_term=h.source_term,
        lexicon_version=h.lexicon_version,
        created_at_ms=h.created_at_ms,
    )


def _mutation_dto(res: LexiconApplyResult) -> LexiconMutationResponse:
    return LexiconMutationResponse(
        group_id=res.group_id,
        lexicon_version=res.lexicon_version,
        rebuilt_fts_token_docs=res.rebuilt_fts_token_docs,
        invalidated_cache_entries=res.invalidated_cache_entries,
        rule=_rule_dto(res.rule) if res.rule is not None else None,
        undone_entry=_hist_dto(res.undone_entry) if res.undone_entry is not None else None,
        rules=[_rule_dto(r) for r in res.rules],
        history=[_hist_dto(h) for h in res.history],
    )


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


def _pin_dto(p: PinnedHighlight) -> PinHighlightDto:
    return PinHighlightDto(
        pin_id=p.pin_id,
        group_id=str(p.group_id),
        dataset_id=str(p.dataset_id),
        source_type=p.source_type,
        title=p.title,
        summary=p.summary,
        start_ts_ms=p.start_ts_ms,
        end_ts_ms=p.end_ts_ms,
        anchor_msg_id=str(p.anchor_msg_id) if p.anchor_msg_id is not None else None,
        msg_ids=[str(x) for x in p.msg_ids],
        metadata_json=p.metadata_json,
        created_at_ms=p.created_at_ms,
    )


@router.get("/api/groups/{group_id}/lexicon", response_model=LexiconStateResponse)
def get_group_lexicon(
    group_id: str,
    service: Annotated[LexiconMemoryService, Depends(get_lexicon_memory_service)],
) -> LexiconStateResponse:
    st = service.get_lexicon_state(GroupId(group_id))
    return LexiconStateResponse(
        group_id=st.group_id,
        lexicon_version=st.lexicon_version,
        rules=[_rule_dto(r) for r in st.rules],
        history=[_hist_dto(h) for h in st.history],
    )


@router.post("/api/groups/{group_id}/lexicon", response_model=LexiconMutationResponse)
def add_group_lexicon_rule(
    group_id: str,
    body: LexiconRuleCreateRequest,
    service: Annotated[LexiconMemoryService, Depends(get_lexicon_memory_service)],
) -> LexiconMutationResponse:
    res = service.add_rule(
        GroupId(group_id),
        rule_type=body.rule_type,
        source_term=body.source_term,
        target_terms=body.target_terms,
        canonical_term=body.canonical_term,
    )
    return _mutation_dto(res)


@router.delete("/api/groups/{group_id}/lexicon/{rule_id}", response_model=LexiconMutationResponse)
def delete_group_lexicon_rule(
    group_id: str,
    rule_id: str,
    service: Annotated[LexiconMemoryService, Depends(get_lexicon_memory_service)],
) -> LexiconMutationResponse:
    res = service.remove_rule(GroupId(group_id), rule_id)
    return _mutation_dto(res)


@router.post("/api/groups/{group_id}/lexicon/undo", response_model=LexiconMutationResponse)
def undo_group_lexicon(
    group_id: str,
    service: Annotated[LexiconMemoryService, Depends(get_lexicon_memory_service)],
) -> LexiconMutationResponse:
    res = service.undo_last(GroupId(group_id))
    return _mutation_dto(res)


@router.get("/api/datasets/{dataset_id}/memory", response_model=MemoryArchaeologyResponse)
def search_dataset_memory(
    dataset_id: str,
    service: Annotated[LexiconMemoryService, Depends(get_lexicon_memory_service)],
    q: Annotated[str, Query(min_length=1)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> MemoryArchaeologyResponse:
    presented = service.search_memory(
        DatasetId(dataset_id),
        query=q,
        interaction_scope=interaction_scope,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        timezone=timezone,
        mode=mode,
    )
    arch = presented.result
    return MemoryArchaeologyResponse(
        dataset_id=presented.dataset_id,
        query=arch.query,
        total_hits=arch.total_hits,
        unique_speakers=arch.unique_speakers,
        active_days=arch.active_days,
        first_observed_msg_id=arch.first_observed_msg_id,
        first_observed_ts_ms=arch.first_observed_ts_ms,
        first_observed_member_key=arch.first_observed_member_key,
        first_distinct_follower_msg_id=arch.first_distinct_follower_msg_id,
        first_distinct_follower_ts_ms=arch.first_distinct_follower_ts_ms,
        first_distinct_follower_member_key=arch.first_distinct_follower_member_key,
        last_observed_msg_id=arch.last_observed_msg_id,
        last_observed_ts_ms=arch.last_observed_ts_ms,
        daily_curve=arch.daily_curve,
        peaks=[
            MemoryPeakNodeDto(
                date=p.date,
                count=p.count,
                unique_speakers=p.unique_speakers,
                start_ts_ms=p.start_ts_ms,
                end_ts_ms=p.end_ts_ms,
                anchor_msg_id=p.anchor_msg_id,
            )
            for p in arch.peaks
        ],
        top_users=arch.top_users,
        first_context=[_msg_dto(m) for m in presented.first_context],
        first_context_target_index=presented.first_context_target_index,
        members={k: _member_dto(v) for k, v in presented.members.items()},
        disclaimer=arch.disclaimer,
    )


@router.get("/api/datasets/{dataset_id}/pins", response_model=list[PinHighlightDto])
def list_dataset_pins(
    dataset_id: str,
    service: Annotated[LexiconMemoryService, Depends(get_lexicon_memory_service)],
) -> list[PinHighlightDto]:
    return [_pin_dto(p) for p in service.list_pins(DatasetId(dataset_id))]


@router.post("/api/datasets/{dataset_id}/pins", response_model=PinHighlightDto)
def create_dataset_pin(
    dataset_id: str,
    body: PinHighlightCreateRequest,
    service: Annotated[LexiconMemoryService, Depends(get_lexicon_memory_service)],
) -> PinHighlightDto:
    saved = service.add_pin(
        DatasetId(dataset_id),
        source_type=body.source_type,
        title=body.title,
        summary=body.summary,
        start_ts_ms=body.start_ts_ms,
        end_ts_ms=body.end_ts_ms,
        anchor_msg_id=body.anchor_msg_id,
        msg_ids=body.msg_ids,
        metadata_json=body.metadata_json,
    )
    return _pin_dto(saved)


@router.delete("/api/datasets/{dataset_id}/pins/{pin_id}", response_model=dict[str, bool])
def delete_dataset_pin(
    dataset_id: str,
    pin_id: str,
    service: Annotated[LexiconMemoryService, Depends(get_lexicon_memory_service)],
) -> dict[str, bool]:
    return {"deleted": service.delete_pin(DatasetId(dataset_id), pin_id)}
