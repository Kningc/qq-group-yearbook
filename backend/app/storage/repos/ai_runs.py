"""SQLite repository for AI runs, their confirmed previews, and per-batch retry state."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Collection, Mapping, Sequence
from typing import Any

import orjson

from app.domain.ai_models import AiBatch, AiBatchStatus, AiRequest, AiRun
from app.storage.codec import compress_json, decompress_json
from app.storage.db import SqliteDatabase

_BATCH_SQL = """
    SELECT b.*, p.preview_hash, p.image_hash, p.confirmed, p.request_zstd
    FROM ai_job_batches b JOIN ai_previews p ON p.batch_id = b.batch_id
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _row_to_run(row: sqlite3.Row) -> AiRun:
    data = decompress_json(bytes(row["run_zstd"]))
    data["spent_tokens"] = int(row["spent_tokens"])
    data["artifact_id"] = row["artifact_id"]
    return AiRun.model_validate(data)


def _row_to_batch(row: sqlite3.Row) -> AiBatch:
    return AiBatch(
        batch_id=str(row["batch_id"]),
        job_id=str(row["job_id"]),
        phase=str(row["phase"]),
        seq=int(row["seq"]),
        label=str(row["label"]),
        request=AiRequest.model_validate(decompress_json(bytes(row["request_zstd"]))),
        preview_hash=str(row["preview_hash"]),
        image_hash=row["image_hash"],
        est_input_tokens=int(row["est_input_tokens"]),
        max_output_tokens=int(row["max_output_tokens"]),
        status=AiBatchStatus(str(row["status"])),
        confirmed=bool(row["confirmed"]),
        attempts=int(row["attempts"]),
        used_tokens=int(row["used_tokens"]),
        result=(
            decompress_json(bytes(row["result_zstd"])) if row["result_zstd"] is not None else None
        ),
        error_code=row["error_code"],
        coverage=orjson.loads(str(row["coverage_json"])),
        updated_at_ms=int(row["updated_at_ms"]),
    )


class SqliteAiRunRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    # ---- runs ----------------------------------------------------------------------------

    def save_run(self, run: AiRun) -> AiRun:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ai_runs(
                    job_id, group_id, dataset_id, mode, spent_tokens, artifact_id, run_zstd,
                    created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    artifact_id = excluded.artifact_id, run_zstd = excluded.run_zstd
                """,
                (
                    run.job_id,
                    run.group_id,
                    run.dataset_id,
                    run.mode.value,
                    run.spent_tokens,
                    run.artifact_id,
                    compress_json(run.model_dump(mode="json")),
                    run.created_at_ms,
                ),
            )
        return run

    def get_run(self, job_id: str) -> AiRun | None:
        with self._db.read_connection() as conn:
            row = conn.execute("SELECT * FROM ai_runs WHERE job_id = ?", (job_id,)).fetchone()
        return _row_to_run(row) if row is not None else None

    def list_runs(self, dataset_id: str, *, limit: int = 30) -> list[AiRun]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_runs WHERE dataset_id = ? ORDER BY created_at_ms DESC LIMIT ?",
                (dataset_id, limit),
            ).fetchall()
        return [_row_to_run(r) for r in rows]

    def add_spent(self, job_id: str, tokens: int) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE ai_runs SET spent_tokens = spent_tokens + ? WHERE job_id = ?",
                (tokens, job_id),
            )

    # ---- previews and batches ------------------------------------------------------------

    def add_batches(self, batches: Sequence[AiBatch], *, confirm_mode: str) -> None:
        now = _now_ms()
        with self._db.transaction() as conn:
            for b in batches:
                conn.execute(
                    """
                    INSERT INTO ai_previews(
                        batch_id, job_id, preview_hash, image_hash, confirm_mode, confirmed,
                        request_zstd, created_at_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        b.batch_id,
                        b.job_id,
                        b.preview_hash,
                        b.image_hash,
                        confirm_mode,
                        int(b.confirmed),
                        compress_json(b.request.model_dump(mode="json")),
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO ai_job_batches(
                        batch_id, job_id, phase, seq, label, status, est_input_tokens,
                        max_output_tokens, coverage_json, updated_at_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        b.batch_id,
                        b.job_id,
                        b.phase,
                        b.seq,
                        b.label,
                        b.status.value,
                        b.est_input_tokens,
                        b.max_output_tokens,
                        orjson.dumps(b.coverage).decode(),
                        now,
                    ),
                )

    def list_batches(self, job_id: str) -> list[AiBatch]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"{_BATCH_SQL} WHERE b.job_id = ? ORDER BY b.phase, b.seq", (job_id,)
            ).fetchall()
        return [_row_to_batch(r) for r in rows]

    def get_batch(self, batch_id: str) -> AiBatch | None:
        with self._db.read_connection() as conn:
            row = conn.execute(f"{_BATCH_SQL} WHERE b.batch_id = ?", (batch_id,)).fetchone()
        return _row_to_batch(row) if row is not None else None

    def mark_confirmed(self, batch_ids: Collection[str]) -> None:
        with self._db.transaction() as conn:
            conn.executemany(
                "UPDATE ai_previews SET confirmed = 1 WHERE batch_id = ?",
                [(b,) for b in batch_ids],
            )

    def claim(self, batch_ids: Collection[str]) -> set[str]:
        """Atomically move sendable batches to `running`; a second caller gets none of them."""
        claimed: set[str] = set()
        with self._db.transaction() as conn:
            for batch_id in batch_ids:
                cur = conn.execute(
                    """
                    UPDATE ai_job_batches
                    SET status = 'running', attempts = attempts + 1, error_code = NULL,
                        updated_at_ms = ?
                    WHERE batch_id = ? AND status IN ('awaiting', 'failed', 'skipped_budget')
                    """,
                    (_now_ms(), batch_id),
                )
                if cur.rowcount:
                    claimed.add(batch_id)
        return claimed

    def finish_batch(
        self,
        batch_id: str,
        status: AiBatchStatus,
        *,
        result: Mapping[str, Any] | None = None,
        error_code: str | None = None,
        used_tokens: int = 0,
    ) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE ai_job_batches
                SET status = ?, result_zstd = ?, error_code = ?, used_tokens = used_tokens + ?,
                    updated_at_ms = ?
                WHERE batch_id = ?
                """,
                (
                    status.value,
                    compress_json(dict(result)) if result is not None else None,
                    error_code,
                    used_tokens,
                    _now_ms(),
                    batch_id,
                ),
            )

    def recover_running(self) -> int:
        """Batches cut off by a crash can be retried; finished ones stay finished."""
        with self._db.transaction() as conn:
            return conn.execute(
                """
                UPDATE ai_job_batches SET status = 'failed', error_code = 'INTERRUPTED'
                WHERE status = 'running'
                """
            ).rowcount
