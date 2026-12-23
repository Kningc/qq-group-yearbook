"""Long-running job inspection, cancellation, and retry endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.api.deps import AiServices, get_ai_services, get_import_service, get_job_runner
from app.api.schemas.dto import JobDto
from app.domain.ids import JobId
from app.jobs.runner import JobRunner
from app.services.import_service import ImportService

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("", response_model=list[JobDto])
def list_jobs(
    runner: Annotated[JobRunner, Depends(get_job_runner)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[JobDto]:
    return [JobDto.model_validate(j.model_dump()) for j in runner.list_recent(limit=limit)]


@router.get("/{job_id}", response_model=JobDto)
def get_job(
    job_id: str,
    runner: Annotated[JobRunner, Depends(get_job_runner)],
) -> JobDto:
    job = runner.get(JobId(job_id))
    return JobDto.model_validate(job.model_dump())


@router.post("/{job_id}/cancel", response_model=JobDto)
def cancel_job(
    job_id: str,
    runner: Annotated[JobRunner, Depends(get_job_runner)],
) -> JobDto:
    job = runner.cancel(JobId(job_id))
    return JobDto.model_validate(job.model_dump())


@router.post("/{job_id}/retry", response_model=JobDto)
def retry_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    service: Annotated[ImportService, Depends(get_import_service)],
    runner: Annotated[JobRunner, Depends(get_job_runner)],
    ai: Annotated[AiServices, Depends(get_ai_services)],
) -> JobDto:
    if runner.get(JobId(job_id)).job_type.startswith("ai_"):
        view, claimed = ai.runs.resume(job_id, {})
        background_tasks.add_task(ai.runs.execute, job_id, claimed)
        return JobDto.model_validate(view.job.model_dump())
    pending_job, retry_params = service.prepare_retry_job(JobId(job_id))
    if retry_params is not None:
        background_tasks.add_task(service.execute_scheduled_retry, pending_job.job_id, retry_params)
    return JobDto.model_validate(pending_job.model_dump())
