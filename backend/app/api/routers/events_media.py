"""M2.3 HTTP routes: event replay, propagation timelines, highlight pool, & safe local assets."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response

from app.api.deps import get_events_media_service
from app.api.routers.lexicon_memory import _member_dto, _msg_dto
from app.api.schemas.m2_events_dto import (
    EventDto,
    EventOverrideRequest,
    EventReplayResponse,
    HighlightCandidateDto,
    HighlightCandidatesResponse,
    ThumbnailCacheClearResponse,
    TimelinesResponse,
)
from app.domain.enums import DisplayMode, InteractionScope
from app.domain.ids import DatasetId, GroupId
from app.services.events_media_service import EventsMediaService, PresentedEventReplay

router = APIRouter(tags=["m2_events_media"])


def _replay_to_dto(res: PresentedEventReplay) -> EventReplayResponse:
    return EventReplayResponse(
        dataset_id=res.dataset_id,
        availability=res.availability,
        diagnostic_reason=res.diagnostic_reason,
        events=[
            EventDto(
                event_id=e.event_id,
                title=e.title,
                start_ts_ms=e.start_ts_ms,
                end_ts_ms=e.end_ts_ms,
                message_count=e.message_count,
                unique_speakers=e.unique_speakers,
                peak_z_score=e.peak_z_score,
                max_reply_depth=e.max_reply_depth,
                parallel_thread_count=e.parallel_thread_count,
                top_terms=e.top_terms,
                threads=e.threads,
                relay_edges=e.relay_edges,
                uncertain_msg_ids=e.uncertain_msg_ids,
                core_msg_ids=e.core_msg_ids,
                is_user_edited=e.is_user_edited,
            )
            for e in res.events
        ],
        core_messages_by_id={k: _msg_dto(v) for k, v in res.core_messages_by_id.items()},
        members={k: _member_dto(v) for k, v in res.members.items()},
    )


@router.get("/api/datasets/{dataset_id}/events", response_model=EventReplayResponse)
def get_dataset_events(
    dataset_id: str,
    service: Annotated[EventsMediaService, Depends(get_events_media_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> EventReplayResponse:
    res = service.get_events(
        DatasetId(dataset_id),
        interaction_scope=interaction_scope,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        timezone=timezone,
        mode=mode,
    )
    return _replay_to_dto(res)


@router.post("/api/datasets/{dataset_id}/events/overrides", response_model=EventReplayResponse)
def apply_dataset_event_override(
    dataset_id: str,
    body: EventOverrideRequest,
    service: Annotated[EventsMediaService, Depends(get_events_media_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> EventReplayResponse:
    res = service.apply_event_override(
        DatasetId(dataset_id),
        action=body.action,
        target_key=body.target_key,
        payload=body.payload,
        interaction_scope=interaction_scope,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        timezone=timezone,
        mode=mode,
    )
    return _replay_to_dto(res)


@router.get("/api/datasets/{dataset_id}/timelines", response_model=TimelinesResponse)
def get_dataset_timelines(
    dataset_id: str,
    service: Annotated[EventsMediaService, Depends(get_events_media_service)],
    kind: Annotated[str, Query()] = "all",
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> TimelinesResponse:
    res = service.get_timelines(
        DatasetId(dataset_id),
        kind=kind,
        interaction_scope=interaction_scope,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        timezone=timezone,
        mode=mode,
    )
    d = res.data
    return TimelinesResponse(
        dataset_id=res.dataset_id,
        disclaimer=str(d.get("disclaimer", "")),
        memes=list(d.get("memes", [])),
        topics=list(d.get("topics", [])),
        stickers=list(d.get("stickers", [])),
        single_user_spam_excluded=dict(d.get("single_user_spam_excluded", {})),
        members={k: _member_dto(v) for k, v in res.members.items()},
    )


@router.get(
    "/api/datasets/{dataset_id}/highlights/candidates",
    response_model=HighlightCandidatesResponse,
)
def get_highlight_candidates(
    dataset_id: str,
    service: Annotated[EventsMediaService, Depends(get_events_media_service)],
    interaction_scope: Annotated[InteractionScope, Query()] = InteractionScope.ALL,
    start_ts_ms: Annotated[int | None, Query()] = None,
    end_ts_ms: Annotated[int | None, Query()] = None,
    timezone: Annotated[str | None, Query()] = None,
    mode: Annotated[DisplayMode, Query()] = DisplayMode.WORKBENCH,
) -> HighlightCandidatesResponse:
    res = service.get_highlight_candidates(
        DatasetId(dataset_id),
        interaction_scope=interaction_scope,
        start_ts_ms=start_ts_ms,
        end_ts_ms=end_ts_ms,
        timezone=timezone,
        mode=mode,
    )
    return HighlightCandidatesResponse(
        dataset_id=res.dataset_id,
        availability=res.availability,
        diagnostic_reason=res.diagnostic_reason,
        candidates=[
            HighlightCandidateDto(
                candidate_id=c.candidate_id,
                title=c.title,
                score=c.score,
                start_ts_ms=c.start_ts_ms,
                end_ts_ms=c.end_ts_ms,
                message_count=c.message_count,
                unique_users=c.unique_users,
                max_reply_depth=c.max_reply_depth,
                max_repeat_chain=c.max_repeat_chain,
                sticker_count=c.sticker_count,
                trigger_reasons=c.trigger_reasons,
                score_breakdown=c.score_breakdown,
                anchor_msg_id=c.anchor_msg_id,
                sample_msg_ids=c.sample_msg_ids,
                participants=c.participants,
                is_pinned=(c.candidate_id in res.pinned_keys or c.anchor_msg_id in res.pinned_keys),
            )
            for c in res.candidates
        ],
        members={k: _member_dto(v) for k, v in res.members.items()},
    )


@router.get("/api/groups/{group_id}/assets/{md5:path}")
def get_group_asset_thumbnail(
    group_id: str,
    md5: str,
    service: Annotated[EventsMediaService, Depends(get_events_media_service)],
    max_px: Annotated[int, Query(ge=64, le=1024)] = 320,
) -> Response:
    """Serve bounded LRU thumbnail via realpath whitelist + same-MD5 backfill (no host paths)."""
    artifact = service.get_safe_asset_thumbnail(GroupId(group_id), md5, max_px=max_px)
    if artifact is None:
        return JSONResponse(
            status_code=404,
            content={"available": False, "md5": md5, "reason": "MISSING_LOCAL_ASSET"},
        )
    return Response(
        content=artifact.data,
        media_type=artifact.media_type,
        headers={
            "Content-Disposition": f'inline; filename="{artifact.safe_filename}"',
            "X-Thumbnail-Cache": "HIT" if artifact.cache_hit else "MISS",
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.delete("/api/cache/thumbnails", response_model=ThumbnailCacheClearResponse)
def clear_thumbnail_cache(
    service: Annotated[EventsMediaService, Depends(get_events_media_service)],
) -> ThumbnailCacheClearResponse:
    removed, freed = service.clear_thumbnail_cache()
    return ThumbnailCacheClearResponse(removed_files=removed, freed_bytes=freed)
