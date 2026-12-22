"""SQLite repository for persistent long-running jobs."""

from __future__ import annotations

import sqlite3
from typing import Any

import orjson

from app.domain.entities import JobRecord
from app.domain.enums import ComputeStatus
from app.domain.errors import NotFoundError
from app.domain.ids import JobId
from app.storage.db import SqliteDatabase


def _row_to_job(row: sqlite3.Row) -> JobRecord:
    cp = orjson.loads(str(row["checkpoint_json"])) if row["checkpoint_json"] else {}
    return JobRecord(
        job_id=JobId(str(row["job_id"])),
        job_type=str(row["job_type"]),
        target_id=str(row["target_id"]) if row["target_id"] is not None else None,
        status=ComputeStatus(str(row["status"])),
        progress=float(row["progress"]),
        checkpoint_json=cp if isinstance(cp, dict) else {},
        error_detail=str(row["error_detail"]) if row["error_detail"] is not None else None,
        created_at_ms=int(row["created_at_ms"]),
        updated_at_ms=int(row["updated_at_ms"]),
    )


class SqliteJobRepository:
    """Persists job state machine transitions and supports dirty-job recovery."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def create_job(self, job: JobRecord) -> JobRecord:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO jobs(
                    job_id, job_type, target_id, status, progress,
                    checkpoint_json, error_detail, created_at_ms, updated_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.job_id,
                    job.job_type,
                    job.target_id,
                    job.status.value,
                    job.progress,
                    orjson.dumps(job.checkpoint_json).decode("utf-8"),
                    job.error_detail,
                    job.created_at_ms,
                    job.updated_at_ms,
                ),
            )
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job.job_id,)).fetchone()
            assert row is not None
            return _row_to_job(row)

    def get_job(self, job_id: JobId) -> JobRecord | None:
        with self._db.read_connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return _row_to_job(row) if row is not None else None

    def list_jobs(self, limit: int = 50) -> list[JobRecord]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY created_at_ms DESC LIMIT ?", (limit,)
            ).fetchall()
            return [_row_to_job(r) for r in rows]

    def update_job(
        self,
        job_id: JobId,
        *,
        status: ComputeStatus,
        progress: float,
        checkpoint_json: dict[str, Any],
        error_detail: str | None,
        updated_at_ms: int,
        target_id: str | None = None,
    ) -> JobRecord:
        with self._db.transaction() as conn:
            if target_id is not None:
                conn.execute(
                    """
                    UPDATE jobs
                    SET target_id = ?,
                        status = ?,
                        progress = ?,
                        checkpoint_json = ?,
                        error_detail = ?,
                        updated_at_ms = ?
                    WHERE job_id = ?
                    """,
                    (
                        target_id,
                        status.value,
                        progress,
                        orjson.dumps(checkpoint_json).decode("utf-8"),
                        error_detail,
                        updated_at_ms,
                        job_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = ?,
                        progress = ?,
                        checkpoint_json = ?,
                        error_detail = ?,
                        updated_at_ms = ?
                    WHERE job_id = ?
                    """,
                    (
                        status.value,
                        progress,
                        orjson.dumps(checkpoint_json).decode("utf-8"),
                        error_detail,
                        updated_at_ms,
                        job_id,
                    ),
                )
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Job not found: {job_id}")
            return _row_to_job(row)

    def list_dirty_running_import_ids(self) -> list[str]:
        """Return target import IDs of any stale RUNNING import jobs prior to recovery."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT target_id FROM jobs
                WHERE status = 'RUNNING' AND job_type = 'import' AND target_id IS NOT NULL
                """
            ).fetchall()
            return [str(r["target_id"]) for r in rows]

    def recover_dirty_running_jobs(self, now_ms: int) -> int:
        """Mark stale RUNNING jobs left over from an unclean shutdown as FAILED."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE jobs
                SET status = 'FAILED',
                    error_detail = 'Interrupted by unexpected process restart; eligible for retry',
                    updated_at_ms = ?
                WHERE status = 'RUNNING'
                """,
                (now_ms,),
            )
            return cur.rowcount
