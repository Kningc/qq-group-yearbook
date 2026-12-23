"""AI settings, permission, generation, and notes: a thin transport over the services."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.api.deps import AiServices, get_ai_services
from app.api.schemas.ai_dto import (
    AiBatchDto,
    AiClearResponse,
    AiConfigResponse,
    AiEndpointDto,
    AiGenerateRequest,
    AiGrantDto,
    AiGrantRequest,
    AiJobResponse,
    AiNoteDto,
    AiNotePatchRequest,
    AiNoteQuoteDto,
    AiPrivacyRiskDto,
    AiRequestImageDto,
    AiRequestResponse,
    AiResumeRequest,
    AiSettingsPatchRequest,
    AiSlotDto,
    AiSlotPatchRequest,
    AiUsageDto,
    VlmCandidateDto,
)
from app.domain.ai_models import AiKind, AiSlot, AiSlotConfig
from app.domain.enums import ComputeStatus
from app.services.ai_note_service import NoteView
from app.services.ai_run_service import AiRunView

router = APIRouter(prefix="/api", tags=["ai"])
Ai = Annotated[AiServices, Depends(get_ai_services)]


# ---- mapping -------------------------------------------------------------------------------


def _slot_dto(s: AiSlotConfig) -> AiSlotDto:
    return AiSlotDto(configured=s.configured, **s.model_dump())


def _config_dto(ai: AiServices) -> AiConfigResponse:
    settings = ai.config.get_settings()
    return AiConfigResponse(
        enabled=settings.enabled,
        max_budget_tokens=settings.max_budget_tokens,
        tone=settings.tone,
        slots=[_slot_dto(s) for s in ai.config.list_slots()],
    )


def _grant_dto(group_id: str, ai: AiServices) -> AiGrantDto:
    grant = ai.grants.current(group_id)
    return AiGrantDto(
        granted=grant is not None,
        problem=ai.grants.problem(group_id, AiSlot.TEXT),
        image_problem=ai.grants.problem(group_id, AiSlot.VISION),
        endpoints=[
            AiEndpointDto(slot=AiSlot(slot), base_url=url, model=model)
            for slot, (url, model) in (grant.endpoints.items() if grant else ())
        ],
        max_tokens=grant.max_tokens if grant else 0,
        created_at_ms=grant.created_at_ms if grant else 0,
    )


def _job_dto(view: AiRunView, ai: AiServices) -> AiJobResponse:
    run, job = view.run, view.job
    show = ai.notes.namer(run.dataset_id)
    return AiJobResponse(
        job_id=run.job_id,
        dataset_id=run.dataset_id,
        kind=run.mode,
        label=show(run.label),
        status=job.status,
        progress=job.progress,
        max_budget_tokens=run.max_budget,
        spent_tokens=run.spent_tokens,
        created_at_ms=run.created_at_ms,
        batches=[
            AiBatchDto(
                batch_id=b.batch_id,
                label=show(b.label),
                target=str(b.info.get("target") or ""),
                status=b.status,
                preview_hash=b.preview_hash,
                risks=[AiPrivacyRiskDto(**r.model_dump()) for r in b.request.risks],
                est_input_tokens=b.est_input_tokens,
                used_tokens=b.used_tokens,
                error_code=b.error_code,
            )
            for b in view.batches
        ],
    )


def _note_dto(v: NoteView) -> AiNoteDto:
    shown, note = v.shown, v.note
    return AiNoteDto(
        kind=note.kind,
        target_id=note.target_id,
        title=shown.title,
        text=shown.text,
        quip=shown.quip,
        quotes=[
            AiNoteQuoteDto(msg_id=q.msg_id, text=q.text, sender=who, time_label=q.time_label)
            for q, who in zip(shown.quotes, v.senders, strict=True)
        ],
        score=shown.score,
        keep=shown.keep,
        data=shown.data,
        hidden=note.hidden,
        edited=shown.edited,
        can_undo=note.previous is not None,
        read_messages=note.read_messages,
        updated_at_ms=note.updated_at_ms,
    )


# ---- settings and permission ---------------------------------------------------------------


@router.get("/ai/config", response_model=AiConfigResponse)
def get_ai_config(ai: Ai) -> AiConfigResponse:
    return _config_dto(ai)


@router.patch("/ai/config", response_model=AiConfigResponse)
def patch_ai_config(body: AiSettingsPatchRequest, ai: Ai) -> AiConfigResponse:
    ai.config.update_settings(
        enabled=body.enabled, max_budget_tokens=body.max_budget_tokens, tone=body.tone
    )
    return _config_dto(ai)


@router.patch("/ai/config/slots/{slot}", response_model=AiSlotDto)
def patch_ai_slot(slot: AiSlot, body: AiSlotPatchRequest, ai: Ai) -> AiSlotDto:
    changes = body.model_dump(exclude_unset=True, exclude={"api_key", "clear_api_key"})
    # Only the temperature may be switched off with an explicit null.
    changes = {k: v for k, v in changes.items() if v is not None or k == "temperature"}
    return _slot_dto(
        ai.config.update_slot(
            slot,
            changes,
            api_key=body.api_key.get_secret_value() if body.api_key else None,
            clear_api_key=body.clear_api_key,
        )
    )


@router.get("/groups/{group_id}/ai/grant", response_model=AiGrantDto)
def get_ai_grant(group_id: str, ai: Ai) -> AiGrantDto:
    return _grant_dto(group_id, ai)


@router.put("/groups/{group_id}/ai/grant", response_model=AiGrantDto)
def give_ai_grant(group_id: str, body: AiGrantRequest, ai: Ai) -> AiGrantDto:
    ai.vlm.require_group(group_id)
    ai.grants.give(
        group_id,
        endpoints={e.slot.value: (e.base_url, e.model) for e in body.endpoints},
        max_tokens=body.max_tokens,
    )
    return _grant_dto(group_id, ai)


@router.delete("/groups/{group_id}/ai/grant", response_model=AiGrantDto)
def withdraw_ai_grant(group_id: str, ai: Ai) -> AiGrantDto:
    ai.grants.withdraw(group_id)
    return _grant_dto(group_id, ai)


# ---- generating ----------------------------------------------------------------------------


@router.post("/datasets/{dataset_id}/ai/generate", response_model=AiJobResponse)
def generate_ai(
    dataset_id: str, body: AiGenerateRequest, background: BackgroundTasks, ai: Ai
) -> AiJobResponse:
    """Write something. Goes out at once when the grant covers it, otherwise not at all."""
    options = body.model_dump(mode="json", exclude_defaults=True, exclude={"kind", "targets"})
    view, claimed = ai.runs.start(dataset_id, body.kind, body.targets, options)
    background.add_task(ai.runs.execute, view.run.job_id, claimed)
    return _job_dto(view, ai)


@router.get("/groups/{group_id}/ai/jobs", response_model=list[AiJobResponse])
def list_open_ai_jobs(group_id: str, ai: Ai) -> list[AiJobResponse]:
    return [_job_dto(v, ai) for v in ai.runs.open_runs(group_id)]


@router.get("/groups/{group_id}/ai/usage", response_model=list[AiUsageDto])
def list_ai_usage(group_id: str, ai: Ai) -> list[AiUsageDto]:
    show = ai.notes.group_namer(group_id)
    return [
        AiUsageDto(
            job_id=u.job_id,
            kind=u.kind,
            label=show(u.label),
            status=ComputeStatus(u.status),
            sent=u.sent,
            spent_tokens=u.spent_tokens,
            created_at_ms=u.created_at_ms,
            current=u.current,
        )
        for u in ai.runs.usage(group_id)
    ]


@router.get("/ai/jobs/{job_id}", response_model=AiJobResponse)
def get_ai_job(job_id: str, ai: Ai) -> AiJobResponse:
    return _job_dto(ai.runs.view(job_id), ai)


@router.get("/ai/jobs/{job_id}/requests/{batch_id}", response_model=AiRequestResponse)
def get_ai_request(job_id: str, batch_id: str, ai: Ai) -> AiRequestResponse:
    view, b = ai.runs.batch(job_id, batch_id)
    images = ai.vlm.preview_images(view.run, b) if b.request.asset_hashes else []
    return AiRequestResponse(
        label=ai.notes.namer(view.run.dataset_id)(b.label),
        base_url=b.request.base_url,
        model=b.request.model,
        body=b.request.body,
        images=[AiRequestImageDto(**i) for i in images],
    )


@router.post("/ai/jobs/{job_id}/resume", response_model=AiJobResponse)
def resume_ai_job(
    job_id: str, body: AiResumeRequest, background: BackgroundTasks, ai: Ai
) -> AiJobResponse:
    view, claimed = ai.runs.resume(job_id, {a.batch_id: a.preview_hash for a in body.accepted})
    background.add_task(ai.runs.execute, job_id, claimed)
    return _job_dto(view, ai)


# ---- notes ---------------------------------------------------------------------------------


@router.get("/datasets/{dataset_id}/ai/notes", response_model=list[AiNoteDto])
def list_ai_notes(
    dataset_id: str, ai: Ai, kind: Annotated[list[AiKind] | None, Query()] = None
) -> list[AiNoteDto]:
    return [_note_dto(v) for v in ai.notes.views(dataset_id, kind or ())]


@router.patch("/datasets/{dataset_id}/ai/notes", response_model=AiNoteDto)
def change_ai_note(dataset_id: str, body: AiNotePatchRequest, ai: Ai) -> AiNoteDto:
    changes = body.model_dump(exclude={"kind", "target_id"})
    return _note_dto(ai.notes.change(dataset_id, body.kind, body.target_id, **changes))


@router.delete("/groups/{group_id}/ai/notes", response_model=AiClearResponse)
def clear_ai_notes(group_id: str, ai: Ai) -> AiClearResponse:
    """Forget all AI words about a group, captions included. Frozen reports keep theirs."""
    captions = ai.vlm.clear(group_id)
    return AiClearResponse(removed=ai.notes.clear(group_id) + captions)


@router.get("/datasets/{dataset_id}/ai/images", response_model=list[VlmCandidateDto])
def list_ai_images(dataset_id: str, ai: Ai) -> list[VlmCandidateDto]:
    """Popular stickers and pictures with the captions they have."""
    return [
        VlmCandidateDto(
            md5=c.md5,
            kind=c.kind,
            count=c.count,
            has_local=c.has_local,
            caption=c.caption,
            meme_tag=c.meme_tag,
        )
        for c in ai.vlm.candidates(dataset_id)
    ]
