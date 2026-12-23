"""Deletion cascades for the AI layer and complete removal of one group."""

from __future__ import annotations

import sqlite3

import orjson

from app.domain.ids import GroupId
from app.storage.codec import decompress_json
from app.storage.db import SqliteDatabase


def purge_ai_for_import(conn: sqlite3.Connection, group_id: str, import_id: str) -> None:
    """Drop AI jobs, notes, and old drafts built from an import.

    Must run before its datasets go: they take `ai_runs` with them, and the job rows would stay.
    """
    for row in conn.execute(
        "SELECT artifact_id, import_ids_json FROM ai_artifacts WHERE group_id = ?", (group_id,)
    ).fetchall():
        if import_id in orjson.loads(str(row["import_ids_json"])):
            conn.execute("DELETE FROM ai_artifacts WHERE artifact_id = ?", (row["artifact_id"],))
    for row in conn.execute(
        "SELECT kind, target_id, import_ids_json FROM ai_notes WHERE group_id = ?", (group_id,)
    ).fetchall():
        if import_id in orjson.loads(str(row["import_ids_json"])):
            conn.execute(
                "DELETE FROM ai_notes WHERE group_id = ? AND kind = ? AND target_id = ?",
                (group_id, row["kind"], row["target_id"]),
            )
    for row in conn.execute(
        "SELECT job_id, run_zstd FROM ai_runs WHERE group_id = ?", (group_id,)
    ).fetchall():
        scope = decompress_json(bytes(row["run_zstd"])).get("scope") or {}
        if import_id in scope.get("import_ids", []):
            conn.execute("DELETE FROM jobs WHERE job_id = ?", (row["job_id"],))


def purge_unused_captions(conn: sqlite3.Connection, group_id: str) -> None:
    """Drop captions of images that no remaining message of the group contains."""
    removed = conn.execute(
        """
        DELETE FROM vlm_captions
        WHERE group_id = ? AND md5 NOT IN (
            SELECT lower(md5) FROM message_elements WHERE group_id = ? AND md5 IS NOT NULL
        )
        """,
        (group_id, group_id),
    ).rowcount
    if removed:
        conn.execute(
            "UPDATE vlm_cache_state SET version = version + 1 WHERE group_id = ?", (group_id,)
        )


class SqliteGroupPurger:
    """Removes every row of one group, including its job history and search index."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def count_frozen_reports(self, group_id: GroupId) -> int:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM recap_plans WHERE group_id = ? AND status = 'frozen'",
                (group_id,),
            ).fetchone()
        return int(row["n"])

    def delete_group(self, group_id: GroupId) -> bool:
        gid = str(group_id)
        with self._db.transaction() as conn:
            if conn.execute("SELECT 1 FROM groups WHERE group_id = ?", (gid,)).fetchone() is None:
                return False
            # Import jobs keep the source path, AI jobs reference the dataset: neither has a
            # foreign key to the group.
            conn.execute(
                """
                DELETE FROM jobs
                WHERE target_id IN (SELECT import_id FROM imports WHERE group_id = ?)
                   OR target_id IN (SELECT dataset_id FROM datasets WHERE group_id = ?)
                   OR job_id IN (SELECT job_id FROM ai_runs WHERE group_id = ?)
                   OR (job_type = 'import' AND status = 'SUCCEEDED'
                       AND target_id NOT IN (SELECT import_id FROM imports))
                """,
                (gid, gid, gid),
            )
            # Explicit, so the triggers that keep the external-content FTS tables in step run.
            conn.execute("DELETE FROM search_variant_docs WHERE group_id = ?", (gid,))
            conn.execute("DELETE FROM groups WHERE group_id = ?", (gid,))
        return True
