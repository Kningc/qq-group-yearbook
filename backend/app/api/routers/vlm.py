"""Optional image captions with their own confirmation and their own disposable cache."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.api.deps import AiServices, get_ai_services
from app.api.routers.ai import job_dto
from app.api.schemas.ai_dto import (
    AiJobResponse,
    AiRunRequest,
    VlmCacheClearResponse,
    VlmCandidateDto,
    VlmCaptionDto,
    VlmCaptionsResponse,
    VlmPreviewRequest,
)
from app.services.ai_run_models import BatchConfirmation

router = APIRouter(prefix="/api/groups/{group_id}/vlm", tags=["vlm"])
Ai = Annotated[AiServices, Depends(get_ai_services)]


@router.get("/candidates", response_model=list[VlmCandidateDto])
def list_vlm_candidates(
    group_id: str, dataset_id: Annotated[str, Query()], ai: Ai
) -> list[VlmCandidateDto]:
    return [
        VlmCandidateDto(
            md5=c.md5,
            kind=c.kind,
            count=c.count,
            has_local=c.has_local,
            caption=c.caption,
            meme_tag=c.meme_tag,
        )
        for c in ai.vlm.candidates(group_id, dataset_id)
    ]


@router.post("/preview", response_model=AiJobResponse)
def create_vlm_preview(group_id: str, body: VlmPreviewRequest, ai: Ai) -> AiJobResponse:
    run = ai.vlm.preview(group_id, body.dataset_id, body.md5s)
    return job_dto(ai.runs.view(run.job_id), ai)


@router.post("/run", response_model=AiJobResponse)
def run_vlm_job(
    group_id: str, body: AiRunRequest, background: BackgroundTasks, ai: Ai
) -> AiJobResponse:
    """Every batch needs both hashes: the text request and the images are confirmed apart."""
    ai.runs.require_group(body.job_id, group_id)
    view, claimed = ai.runs.confirm(
        body.job_id,
        [BatchConfirmation(c.batch_id, c.preview_hash, c.image_hash) for c in body.confirmations],
    )
    background.add_task(ai.runs.execute, body.job_id, claimed)
    return job_dto(view, ai)


@router.get("/captions", response_model=VlmCaptionsResponse)
def list_vlm_captions(group_id: str, ai: Ai) -> VlmCaptionsResponse:
    captions, version = ai.vlm.list_captions(group_id)
    return VlmCaptionsResponse(
        group_id=group_id,
        cache_version=version,
        captions=[
            VlmCaptionDto(
                md5=c.md5,
                model_id=c.model_id,
                caption=c.caption,
                meme_tag=c.meme_tag,
                created_at_ms=c.created_at_ms,
            )
            for c in captions
        ],
    )


@router.delete("/cache", response_model=VlmCacheClearResponse)
def clear_vlm_cache(group_id: str, ai: Ai) -> VlmCacheClearResponse:
    return VlmCacheClearResponse(removed=ai.vlm.clear(group_id))
