"""SQLite repository for AI runs, their confirmed previews, and per-batch retry state."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass

import orjson

from app.domain.ai_models import AiBatch, AiBatchStatus, AiKind, AiRequest, AiRun
from app.storage.codec import compress_json, decompress_json
from app.storage.db import SqliteDatabase

_KINDS = frozenset(k.value for k in AiKind)
_BATCH_SQL = """
    SELECT b.*, p.preview_hash, p.image_hash, p.confirmed, p.request_zstd
    FROM ai_job_batches b JOIN ai_previews p ON p.batch_id = b.batch_id
"""


@dataclass(frozen=True)
class AiUsage:
    """One line of the usage list."""

    job_id: str
    kind: str
    label: str
    status: str
    sent: int
    spent_tokens: int
    created_at_ms: int
    #: False for runs of older versions, which cannot be opened any more.
    current: bool


def _now_ms() -> int:
    return int(time.time() * 1000)


def _row_to_run(row: sqlite3.Row) -> AiRun:
    data = decompress_json(bytes(row["run_zstd"]))
    data["spent_tokens"] = int(row["spent_tokens"])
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
        error_code=row["error_code"],
        info=orjson.loads(str(row["coverage_json"])),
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
                    job_id, group_id, dataset_id, mode, spent_tokens, run_zstd, created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.job_id,
                    run.group_id,
                    run.dataset_id,
                    run.mode.value,
                    run.spent_tokens,
                    compress_json(run.model_dump(mode="json")),
                    run.created_at_ms,
                ),
            )
        return run

    def get_run(self, job_id: str) -> AiRun | None:
        """A run of this version. Older ones can only be listed."""
        with self._db.read_connection() as conn:
            row = conn.execute("SELECT * FROM ai_runs WHERE job_id = ?", (job_id,)).fetchone()
        return _row_to_run(row) if row is not None and row["mode"] in _KINDS else None

    def list_usage(self, group_id: str, *, limit: int = 100) -> list[AiUsage]:
        """What was sent and what it cost, runs of older versions included."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT r.*, j.status, (
                    SELECT COUNT(*) FROM ai_job_batches b
                    WHERE b.job_id = r.job_id AND b.attempts > 0
                ) AS sent
                FROM ai_runs r JOIN jobs j ON j.job_id = r.job_id
                WHERE r.group_id = ? ORDER BY r.created_at_ms DESC LIMIT ?
                """,
                (group_id, limit),
            ).fetchall()
        return [
            AiUsage(
                job_id=str(r["job_id"]),
                kind=str(r["mode"]),
                label=str(decompress_json(bytes(r["run_zstd"])).get("label") or ""),
                status=str(r["status"]),
                sent=int(r["sent"]),
                spent_tokens=int(r["spent_tokens"]),
                created_at_ms=int(r["created_at_ms"]),
                current=str(r["mode"]) in _KINDS,
            )
            for r in rows
        ]

    def running_jobs(self, group_id: str) -> list[str]:
        """Jobs of this version that are still under way or wait for an answer."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT r.job_id, r.mode FROM ai_runs r JOIN jobs j ON j.job_id = r.job_id
                WHERE r.group_id = ? AND j.status IN ('RUNNING', 'PAUSED')
                ORDER BY r.created_at_ms
                """,
                (group_id,),
            ).fetchall()
        return [str(r["job_id"]) for r in rows if r["mode"] in _KINDS]

    def add_spent(self, job_id: str, tokens: int) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE ai_runs SET spent_tokens = spent_tokens + ? WHERE job_id = ?",
                (tokens, job_id),
            )

    # ---- previews and batches ------------------------------------------------------------

    def add_batches(self, batches: Sequence[AiBatch]) -> None:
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
                        "preauthorized",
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
                        orjson.dumps(b.info).decode(),
                        now,
                    ),
                )

    def list_batches(self, job_id: str) -> list[AiBatch]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"{_BATCH_SQL} WHERE b.job_id = ? ORDER BY b.phase, b.seq", (job_id,)
            ).fetchall()
        return [_row_to_batch(r) for r in rows]

    def replace_request(self, batch: AiBatch) -> None:
        """Store the request as today's settings would send it. The batch must not be running."""
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE ai_previews
                SET preview_hash = ?, image_hash = ?, confirmed = 0, request_zstd = ?
                WHERE batch_id = ? AND EXISTS (
                    SELECT 1 FROM ai_job_batches b
                    WHERE b.batch_id = ai_previews.batch_id AND b.status != 'running'
                )
                """,
                (
                    batch.preview_hash,
                    batch.image_hash,
                    compress_json(batch.request.model_dump(mode="json")),
                    batch.batch_id,
                ),
            )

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
        error_code: str | None = None,
        used_tokens: int = 0,
    ) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE ai_job_batches
                SET status = ?, error_code = ?, used_tokens = used_tokens + ?,
                    updated_at_ms = ?
                WHERE batch_id = ?
                """,
                (
                    status.value,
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
