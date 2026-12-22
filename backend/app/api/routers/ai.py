"""M5 AI configuration, previews, runs, and copy review: a thin transport over the services."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends

from app.api.deps import AiServices, get_ai_services
from app.api.routers.studio import plan_dto
from app.api.schemas.ai_dto import (
    AiArtifactDetailResponse,
    AiArtifactDto,
    AiArtifactVersionDto,
    AiBatchDetailResponse,
    AiBatchDto,
    AiConfigResponse,
    AiDeleteResponse,
    AiGrantStepDto,
    AiIssueDto,
    AiJobResponse,
    AiPreviewImageDto,
    AiPreviewRequest,
    AiQuoteDto,
    AiRegenerateRequest,
    AiRetryRequest,
    AiReviewRequest,
    AiRunRequest,
    AiSectionDto,
    AiSettingsPatchRequest,
    AiSlotDto,
    AiSlotPatchRequest,
    AiTheatreLineDto,
    AiVerifyRequest,
    PlanAiAttachRequest,
    PlanAiAttachResponse,
    PlanAiPatchRequest,
    PlanAiSkippedDto,
)
from app.api.schemas.studio_dto import RecapPlanDto
from app.domain.ai_models import AiArtifact, AiBatch, AiMode, AiSection, AiSlot, AiSlotConfig
from app.services.ai_artifact_service import SectionEdit
from app.services.ai_material import AiScope
from app.services.ai_run_factory import PreviewSpec
from app.services.ai_run_models import AiRunView, BatchConfirmation

router = APIRouter(prefix="/api", tags=["ai"])
Ai = Annotated[AiServices, Depends(get_ai_services)]


# ---- mapping -------------------------------------------------------------------------------


def _config_dto(ai: AiServices) -> AiConfigResponse:
    settings = ai.config.get_settings()
    return AiConfigResponse(
        enabled=settings.enabled,
        max_budget_tokens=settings.max_budget_tokens,
        default_confirm_mode=settings.default_confirm_mode,
        slots=[_slot_dto(s) for s in ai.config.list_slots()],
    )


def _slot_dto(s: AiSlotConfig) -> AiSlotDto:
    return AiSlotDto(configured=s.configured, **s.model_dump())


def _batch_dto(b: AiBatch, prices: dict[AiSlot, tuple[float, float]]) -> AiBatchDto:
    price_in, price_out = prices[b.request.slot]
    return AiBatchDto(
        batch_id=b.batch_id,
        phase=b.phase,
        seq=b.seq,
        label=b.label,
        status=b.status,
        confirmed=b.confirmed,
        preview_hash=b.preview_hash,
        image_hash=b.image_hash,
        model=b.request.model,
        base_url=b.request.base_url,
        est_input_tokens=b.est_input_tokens,
        max_output_tokens=b.max_output_tokens,
        est_cost=round(
            (b.est_input_tokens * price_in + b.max_output_tokens * price_out) / 1_000_000, 6
        ),
        used_tokens=b.used_tokens,
        attempts=b.attempts,
        error_code=b.error_code,
        coverage={k: v for k, v in b.coverage.items() if k != "subject"},
    )


def job_dto(view: AiRunView, ai: AiServices) -> AiJobResponse:
    run, job = view.run, view.job
    prices = {s.slot: (s.input_price, s.output_price) for s in ai.config.list_slots()}
    return AiJobResponse(
        job_id=run.job_id,
        dataset_id=run.dataset_id,
        mode=run.mode,
        label=ai.artifacts.show_label(run.dataset_id, run.label),
        status=job.status,
        progress=job.progress,
        error_detail=job.error_detail,
        confirm_mode=run.confirm_mode,
        preauth_hash=run.preauth_hash,
        preauth_confirmed=run.preauth_confirmed,
        grant=[
            AiGrantStepDto(phase=phase, base_url=url, model=model)
            for phase, (url, model) in run.grant_endpoints.items()
        ],
        awaiting_phase=view.awaiting_phase,
        max_budget_tokens=run.max_budget,
        spent_tokens=run.spent_tokens,
        coverage=run.context.get("coverage", {}),
        artifact_id=run.artifact_id,
        created_at_ms=run.created_at_ms,
        batches=[_batch_dto(b, prices) for b in view.batches],
    )


def _section_dto(s: AiSection, display: dict[str, Any], *, usable: bool) -> AiSectionDto:
    return AiSectionDto(
        section_id=s.section_id,
        kind=s.kind,
        slot=s.slot,
        title=s.title,
        text=s.text,
        evidence_tier=s.evidence_tier,
        evidence_ids=list(s.evidence_ids),
        evidence_labels=list(s.evidence_labels),
        quotes=[
            AiQuoteDto(msg_id=q.msg_id, text=q.text, time_label=q.time_label) for q in s.quotes
        ],
        lines=[AiTheatreLineDto(speaker=x.speaker, text=x.text) for x in s.lines],
        subject_member_key=s.subject_member_key,
        status=s.status,
        requires_human_review=s.requires_human_review,
        review=s.review,
        publishable=s.publishable and usable,
        issues=[AiIssueDto(code=i.code, message=i.message, blocking=i.blocking) for i in s.issues],
        edited=s.edited,
        display=display,
    )


def _artifact_dto(artifact: AiArtifact, ai: AiServices) -> AiArtifactDto:
    p = ai.artifacts.present(artifact)
    a = p.artifact
    return AiArtifactDto(
        artifact_id=a.artifact_id,
        lineage_id=a.lineage_id,
        version=a.version,
        is_latest=p.is_latest,
        dataset_id=a.dataset_id,
        job_id=a.job_id,
        mode=a.mode,
        label=ai.artifacts.show_label(a.dataset_id, a.label),
        origin=a.origin,
        in_scope=p.in_scope,
        captions_stale=p.captions_stale,
        needs_regeneration=p.needs_regeneration,
        coverage=a.coverage,
        stats=a.stats,
        sections=[
            _section_dto(s, p.display[s.section_id], usable=not p.needs_regeneration)
            for s in a.sections
        ],
        created_at_ms=a.created_at_ms,
    )


def _detail(artifact: AiArtifact, ai: AiServices) -> AiArtifactDetailResponse:
    return AiArtifactDetailResponse(
        artifact=_artifact_dto(artifact, ai),
        versions=[
            AiArtifactVersionDto(
                artifact_id=v.artifact_id,
                version=v.version,
                origin=v.origin,
                created_at_ms=v.created_at_ms,
            )
            for v in ai.artifacts.list_versions(artifact.artifact_id)
        ],
    )


# ---- configuration -------------------------------------------------------------------------


@router.get("/ai/config", response_model=AiConfigResponse)
def get_ai_config(ai: Ai) -> AiConfigResponse:
    return _config_dto(ai)


@router.patch("/ai/config", response_model=AiConfigResponse)
def patch_ai_config(body: AiSettingsPatchRequest, ai: Ai) -> AiConfigResponse:
    ai.config.update_settings(
        enabled=body.enabled,
        max_budget_tokens=body.max_budget_tokens,
        default_confirm_mode=body.default_confirm_mode,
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


# ---- previews and runs ---------------------------------------------------------------------


@router.post("/datasets/{dataset_id}/ai/preview", response_model=AiJobResponse)
def create_ai_preview(dataset_id: str, body: AiPreviewRequest, ai: Ai) -> AiJobResponse:
    options = body.model_dump(
        mode="json",
        exclude_none=True,
        exclude={
            "mode",
            "confirm_mode",
            "max_budget_tokens",
            "timezone",
            "interaction_scope",
            "start_ts_ms",
            "end_ts_ms",
            "use_captions",
            "period_a",
            "period_b",
        },
    )
    for name, period in (("period_a", body.period_a), ("period_b", body.period_b)):
        if period is not None:
            options[name] = [period.start_date, period.end_date]
    run = ai.previews.preview(
        dataset_id,
        PreviewSpec(
            mode=AiMode(body.mode),
            options=options,
            scope=AiScope(
                start_ts_ms=body.start_ts_ms,
                end_ts_ms=body.end_ts_ms,
                timezone=body.timezone,
                interaction_scope=body.interaction_scope,
                use_captions=body.use_captions,
            ),
            confirm_mode=body.confirm_mode,
            max_budget_tokens=body.max_budget_tokens,
        ),
    )
    return job_dto(ai.runs.view(run.job_id), ai)


@router.post("/datasets/{dataset_id}/ai/run", response_model=AiJobResponse)
def run_ai_job(
    dataset_id: str, body: AiRunRequest, background: BackgroundTasks, ai: Ai
) -> AiJobResponse:
    view, claimed = ai.runs.confirm(
        body.job_id,
        [BatchConfirmation(c.batch_id, c.preview_hash, c.image_hash) for c in body.confirmations],
        preauth_hash=body.preauth_hash,
        dataset_id=dataset_id,
    )
    background.add_task(ai.runs.execute, body.job_id, claimed)
    return job_dto(view, ai)


@router.get("/datasets/{dataset_id}/ai/jobs", response_model=list[AiJobResponse])
def list_ai_jobs(dataset_id: str, ai: Ai) -> list[AiJobResponse]:
    return [job_dto(v, ai) for v in ai.runs.list_views(dataset_id)]


@router.get("/ai/jobs/{job_id}", response_model=AiJobResponse)
def get_ai_job(job_id: str, ai: Ai) -> AiJobResponse:
    return job_dto(ai.runs.view(job_id), ai)


@router.get("/ai/jobs/{job_id}/batches/{batch_id}", response_model=AiBatchDetailResponse)
def get_ai_batch(job_id: str, batch_id: str, ai: Ai) -> AiBatchDetailResponse:
    view, batch = ai.runs.batch_detail(job_id, batch_id)
    prices = {s.slot: (s.input_price, s.output_price) for s in ai.config.list_slots()}
    return AiBatchDetailResponse(
        batch=_batch_dto(batch, prices),
        request_body=batch.request.body,
        images=(
            [AiPreviewImageDto(**i) for i in ai.vlm.preview_images(view.run, batch)]
            if batch.request.asset_hashes
            else []
        ),
    )


@router.post("/ai/jobs/{job_id}/retry", response_model=AiJobResponse)
def retry_ai_job(
    job_id: str, background: BackgroundTasks, ai: Ai, body: AiRetryRequest | None = None
) -> AiJobResponse:
    view, claimed = ai.runs.retry(job_id, body.batch_ids if body else None)
    background.add_task(ai.runs.execute, job_id, claimed)
    return job_dto(view, ai)


@router.post("/ai/jobs/{job_id}/continue", response_model=AiJobResponse)
def continue_ai_job(job_id: str, background: BackgroundTasks, ai: Ai) -> AiJobResponse:
    view, claimed = ai.runs.continue_partial(job_id)
    background.add_task(ai.runs.execute, job_id, claimed)
    return job_dto(view, ai)


# ---- copy: verify, review, regenerate ------------------------------------------------------


@router.get("/datasets/{dataset_id}/ai/artifacts", response_model=list[AiArtifactDto])
def list_ai_artifacts(dataset_id: str, ai: Ai) -> list[AiArtifactDto]:
    return [_artifact_dto(p.artifact, ai) for p in ai.artifacts.list_latest(dataset_id)]


@router.get("/ai/artifacts/{artifact_id}", response_model=AiArtifactDetailResponse)
def get_ai_artifact(artifact_id: str, ai: Ai) -> AiArtifactDetailResponse:
    return _detail(ai.artifacts.get(artifact_id), ai)


@router.post("/ai/artifacts/{artifact_id}/verify", response_model=AiArtifactDetailResponse)
def verify_ai_artifact(artifact_id: str, body: AiVerifyRequest, ai: Ai) -> AiArtifactDetailResponse:
    edits = [
        SectionEdit(
            section_id=s.section_id,
            title=s.title,
            text=s.text,
            evidence_ids=tuple(s.evidence_ids) if s.evidence_ids is not None else None,
            quotes=(tuple((q.msg_id, q.text) for q in s.quotes) if s.quotes is not None else None),
            lines=tuple((x.speaker, x.text) for x in s.lines) if s.lines is not None else None,
        )
        for s in body.sections
    ]
    return _detail(ai.artifacts.edit_and_verify(artifact_id, edits), ai)


@router.post("/ai/artifacts/{artifact_id}/review", response_model=AiArtifactDetailResponse)
def review_ai_section(artifact_id: str, body: AiReviewRequest, ai: Ai) -> AiArtifactDetailResponse:
    return _detail(ai.artifacts.review(artifact_id, body.section_id, body.decision), ai)


@router.post("/ai/artifacts/{artifact_id}/regenerate", response_model=AiJobResponse)
def regenerate_ai_section(artifact_id: str, body: AiRegenerateRequest, ai: Ai) -> AiJobResponse:
    """Prepare a rewrite of one section. It still needs its own confirmation."""
    artifact, section = ai.artifacts.latest_section(artifact_id, body.section_id)
    run = ai.ondemand.preview_regenerate(artifact, section)
    return job_dto(ai.runs.view(run.job_id), ai)


@router.delete("/ai/artifacts/{artifact_id}", response_model=AiDeleteResponse)
def delete_ai_artifact(artifact_id: str, ai: Ai) -> AiDeleteResponse:
    return AiDeleteResponse(deleted_versions=ai.artifacts.delete(artifact_id))


# ---- attaching to reports ------------------------------------------------------------------


@router.post("/plans/{plan_id}/ai", response_model=PlanAiAttachResponse)
def attach_plan_ai(plan_id: str, body: PlanAiAttachRequest, ai: Ai) -> PlanAiAttachResponse:
    result = ai.studio.attach(plan_id, body.artifact_id, body.section_ids)
    return PlanAiAttachResponse(
        plan=plan_dto(result.plan),
        attached=result.attached,
        skipped=[PlanAiSkippedDto(section_id=s, reason=r) for s, r in result.skipped],
    )


@router.patch("/plans/{plan_id}/ai", response_model=RecapPlanDto)
def patch_plan_ai(plan_id: str, body: PlanAiPatchRequest, ai: Ai) -> RecapPlanDto:
    return plan_dto(
        ai.studio.update(
            plan_id,
            show_interpretation=body.show_interpretation,
            show_awards=body.show_awards,
            show_theatre=body.show_theatre,
            remove_section_ids=body.remove_section_ids,
        )
    )
