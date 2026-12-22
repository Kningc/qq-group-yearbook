"""Unified long-running job state machine (PENDING/RUNNING/PAUSED/SUCCEEDED/FAILED/CANCELLED)."""

from __future__ import annotations

import time
import uuid
from typing import Any

from app.domain.entities import JobRecord
from app.domain.enums import ComputeStatus
from app.domain.errors import JobStateError, NotFoundError
from app.domain.ids import JobId
from app.domain.ports import JobRepository

_ALLOWED_TRANSITIONS: dict[ComputeStatus, frozenset[ComputeStatus]] = {
    ComputeStatus.PENDING: frozenset(
        {ComputeStatus.RUNNING, ComputeStatus.CANCELLED, ComputeStatus.FAILED}
    ),
    ComputeStatus.RUNNING: frozenset(
        {
            ComputeStatus.RUNNING,
            ComputeStatus.PAUSED,
            ComputeStatus.SUCCEEDED,
            ComputeStatus.FAILED,
            ComputeStatus.CANCELLED,
        }
    ),
    ComputeStatus.PAUSED: frozenset({ComputeStatus.RUNNING, ComputeStatus.CANCELLED}),
    ComputeStatus.FAILED: frozenset({ComputeStatus.PENDING}),
    ComputeStatus.CANCELLED: frozenset({ComputeStatus.PENDING}),
    ComputeStatus.SUCCEEDED: frozenset(),
}


def _now_ms() -> int:
    return int(time.time() * 1000)


class JobRunner:
    """Manages persistent job lifecycle, progress updates, cancellation, and retry."""

    def __init__(self, repo: JobRepository) -> None:
        self._repo = repo

    def create(
        self,
        job_type: str,
        *,
        target_id: str | None = None,
        checkpoint: dict[str, Any] | None = None,
    ) -> JobRecord:
        now = _now_ms()
        record = JobRecord(
            job_id=JobId(f"job_{uuid.uuid4().hex[:12]}"),
            job_type=job_type,
            target_id=target_id,
            status=ComputeStatus.PENDING,
            progress=0.0,
            checkpoint_json=checkpoint or {},
            error_detail=None,
            created_at_ms=now,
            updated_at_ms=now,
        )
        return self._repo.create_job(record)

    def get(self, job_id: JobId) -> JobRecord:
        job = self._repo.get_job(job_id)
        if job is None:
            raise NotFoundError(f"Job not found: {job_id}")
        return job

    def list_recent(self, limit: int = 50) -> list[JobRecord]:
        return self._repo.list_jobs(limit=limit)

    def _transition(
        self,
        job_id: JobId,
        target_status: ComputeStatus,
        *,
        progress: float | None = None,
        checkpoint: dict[str, Any] | None = None,
        error_detail: str | None = None,
        target_id: str | None = None,
    ) -> JobRecord:
        current = self.get(job_id)
        allowed = _ALLOWED_TRANSITIONS.get(current.status, frozenset())
        if target_status not in allowed:
            raise JobStateError(
                f"Cannot transition job {job_id} from {current.status.value} "
                f"to {target_status.value}",
                details={
                    "job_id": str(job_id),
                    "from": current.status.value,
                    "to": target_status.value,
                },
            )
        next_progress = current.progress if progress is None else max(0.0, min(1.0, progress))
        next_checkpoint = current.checkpoint_json if checkpoint is None else checkpoint
        return self._repo.update_job(
            job_id,
            status=target_status,
            progress=next_progress,
            checkpoint_json=next_checkpoint,
            error_detail=error_detail,
            updated_at_ms=_now_ms(),
            target_id=target_id,
        )

    def start(
        self,
        job_id: JobId,
        *,
        checkpoint: dict[str, Any] | None = None,
        target_id: str | None = None,
    ) -> JobRecord:
        return self._transition(
            job_id, ComputeStatus.RUNNING, checkpoint=checkpoint, target_id=target_id
        )

    def report_progress(
        self,
        job_id: JobId,
        progress: float,
        *,
        checkpoint: dict[str, Any] | None = None,
    ) -> JobRecord:
        return self._transition(
            job_id,
            ComputeStatus.RUNNING,
            progress=progress,
            checkpoint=checkpoint,
        )

    def pause(self, job_id: JobId, *, checkpoint: dict[str, Any] | None = None) -> JobRecord:
        return self._transition(job_id, ComputeStatus.PAUSED, checkpoint=checkpoint)

    def succeed(self, job_id: JobId, *, checkpoint: dict[str, Any] | None = None) -> JobRecord:
        return self._transition(
            job_id,
            ComputeStatus.SUCCEEDED,
            progress=1.0,
            checkpoint=checkpoint,
            error_detail=None,
        )

    def fail(
        self,
        job_id: JobId,
        error_detail: str,
        *,
        checkpoint: dict[str, Any] | None = None,
    ) -> JobRecord:
        return self._transition(
            job_id,
            ComputeStatus.FAILED,
            checkpoint=checkpoint,
            error_detail=error_detail,
        )

    def cancel(self, job_id: JobId) -> JobRecord:
        return self._transition(job_id, ComputeStatus.CANCELLED)

    def retry(self, job_id: JobId) -> JobRecord:
        return self._transition(job_id, ComputeStatus.PENDING, error_detail=None)

    def execute_retryable(
        self,
        job_id: JobId,
        work: Any,
    ) -> JobRecord:
        """Drive a PENDING/FAILED job through retry -> RUNNING -> SUCCEEDED/FAILED."""
        current = self.get(job_id)
        if current.status in (ComputeStatus.FAILED, ComputeStatus.CANCELLED):
            self.retry(job_id)
        self.start(job_id)
        try:
            result = work()
        except BaseException as exc:
            self.fail(job_id, type(exc).__name__)
            raise
        checkpoint = result if isinstance(result, dict) else {"result": str(result)}
        return self.succeed(job_id, checkpoint=checkpoint)
