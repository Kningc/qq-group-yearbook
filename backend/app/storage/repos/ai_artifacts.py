"""SQLite repositories for AI copy versions and the isolated VLM caption cache."""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Sequence

import orjson

from app.domain.ai_models import AiArtifact, VlmCaption
from app.storage.codec import compress_json, decompress_json
from app.storage.db import SqliteDatabase


def _row_to_artifact(row: sqlite3.Row) -> AiArtifact:
    return AiArtifact.model_validate(decompress_json(bytes(row["artifact_zstd"])))


def _needs_review(artifact: AiArtifact) -> bool:
    return any(s.requires_human_review and not s.publishable for s in artifact.sections)


class SqliteAiArtifactRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def save(self, artifact: AiArtifact) -> AiArtifact:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ai_artifacts(
                    artifact_id, lineage_id, version, group_id, dataset_id, mode, import_ids_json,
                    vlm_cache_version, requires_human_review, artifact_zstd, created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(artifact_id) DO UPDATE SET
                    requires_human_review = excluded.requires_human_review,
                    artifact_zstd = excluded.artifact_zstd
                """,
                (
                    artifact.artifact_id,
                    artifact.lineage_id,
                    artifact.version,
                    artifact.group_id,
                    artifact.dataset_id,
                    artifact.mode.value,
                    orjson.dumps(artifact.scope.get("import_ids", [])).decode(),
                    artifact.vlm_cache_version,
                    int(_needs_review(artifact)),
                    compress_json(artifact.model_dump(mode="json")),
                    artifact.created_at_ms,
                ),
            )
        return artifact

    def get(self, artifact_id: str) -> AiArtifact | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM ai_artifacts WHERE artifact_id = ?", (artifact_id,)
            ).fetchone()
        return _row_to_artifact(row) if row is not None else None

    def list_latest(self, dataset_id: str) -> list[AiArtifact]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT a.* FROM ai_artifacts a
                WHERE a.dataset_id = ? AND a.version = (
                    SELECT MAX(v.version) FROM ai_artifacts v WHERE v.lineage_id = a.lineage_id
                )
                ORDER BY a.created_at_ms DESC, a.artifact_id
                """,
                (dataset_id,),
            ).fetchall()
        return [_row_to_artifact(r) for r in rows]

    def list_versions(self, lineage_id: str) -> list[AiArtifact]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_artifacts WHERE lineage_id = ? ORDER BY version DESC",
                (lineage_id,),
            ).fetchall()
        return [_row_to_artifact(r) for r in rows]

    def delete_lineage(self, lineage_id: str) -> int:
        with self._db.transaction() as conn:
            return conn.execute(
                "DELETE FROM ai_artifacts WHERE lineage_id = ?", (lineage_id,)
            ).rowcount


class SqliteVlmCaptionRepository:
    """Read-only semantic captions. Clearing them can never change a statistic."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _bump(conn: sqlite3.Connection, group_id: str) -> None:
        conn.execute(
            """
            INSERT INTO vlm_cache_state(group_id, version) VALUES (?, 1)
            ON CONFLICT(group_id) DO UPDATE SET version = version + 1
            """,
            (group_id,),
        )

    def cache_version(self, group_id: str) -> int:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT version FROM vlm_cache_state WHERE group_id = ?", (group_id,)
            ).fetchone()
        return int(row["version"]) if row is not None else 0

    def save_many(self, captions: Sequence[VlmCaption]) -> None:
        if not captions:
            return
        with self._db.transaction() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO vlm_captions(
                    group_id, md5, model_id, caption, meme_tag, asset_hash, task_version,
                    created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.group_id,
                        c.md5,
                        c.model_id,
                        c.caption,
                        c.meme_tag,
                        c.asset_hash,
                        c.task_version,
                        c.created_at_ms,
                    )
                    for c in captions
                ],
            )
            self._bump(conn, captions[0].group_id)

    def list_captions(self, group_id: str, md5s: Collection[str] | None = None) -> list[VlmCaption]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM vlm_captions WHERE group_id = ? ORDER BY created_at_ms DESC, md5",
                (group_id,),
            ).fetchall()
        return [
            VlmCaption.model_validate(dict(r))
            for r in rows
            if md5s is None or str(r["md5"]) in md5s
        ]

    def clear(self, group_id: str) -> int:
        """Drop every caption of the group, plus recognition jobs that produced them."""
        with self._db.transaction() as conn:
            removed = conn.execute(
                "DELETE FROM vlm_captions WHERE group_id = ?", (group_id,)
            ).rowcount
            conn.execute(
                """
                DELETE FROM jobs WHERE status != 'RUNNING' AND job_id IN (
                    SELECT job_id FROM ai_runs WHERE group_id = ? AND mode = 'vlm'
                )
                """,
                (group_id,),
            )
            self._bump(conn, group_id)
        return removed

    def group_image_md5s(self, group_id: str) -> set[str]:
        """Images that really occur in this group; nothing else may be sent for recognition."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT lower(md5) AS md5 FROM message_elements
                WHERE group_id = ? AND elem_type = 'image' AND md5 IS NOT NULL
                """,
                (group_id,),
            ).fetchall()
        return {str(r["md5"]) for r in rows}
