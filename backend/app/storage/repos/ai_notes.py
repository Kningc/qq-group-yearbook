"""SQLite repositories for AI notes and for the permission to send a group's chat."""

from __future__ import annotations

from collections.abc import Collection, Sequence

import orjson

from app.domain.ai_models import AiGrant, AiKind, AiNote
from app.storage.db import SqliteDatabase


class SqliteAiNoteRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def get(self, group_id: str, kind: AiKind, target_id: str, scope: str) -> AiNote | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT note_json FROM ai_notes "
                "WHERE group_id = ? AND kind = ? AND target_id = ? AND scope = ?",
                (group_id, kind.value, target_id, scope),
            ).fetchone()
        return AiNote.model_validate_json(str(row[0])) if row is not None else None

    def list_notes(self, group_id: str, kinds: Collection[AiKind] = ()) -> list[AiNote]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT note_json FROM ai_notes WHERE group_id = ? ORDER BY kind, target_id",
                (group_id,),
            ).fetchall()
        notes = [AiNote.model_validate_json(str(r[0])) for r in rows]
        return [n for n in notes if not kinds or n.kind in kinds]

    def save_many(self, notes: Sequence[AiNote]) -> None:
        with self._db.transaction() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO ai_notes(
                    group_id, kind, target_id, scope, import_ids_json, note_json, updated_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        n.group_id,
                        n.kind.value,
                        n.target_id,
                        n.scope,
                        orjson.dumps(list(n.import_ids)).decode(),
                        n.model_dump_json(),
                        n.updated_at_ms,
                    )
                    for n in notes
                ],
            )

    def clear(self, group_id: str) -> int:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM ai_notes WHERE group_id = ?", (group_id,)).rowcount


class SqliteAiGrantRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def get(self, group_id: str) -> AiGrant | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT grant_json FROM ai_grants WHERE group_id = ?", (group_id,)
            ).fetchone()
        return AiGrant.model_validate_json(str(row[0])) if row is not None else None

    def save(self, grant: AiGrant) -> AiGrant:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO ai_grants(group_id, grant_json, created_at_ms) "
                "VALUES (?, ?, ?)",
                (grant.group_id, grant.model_dump_json(), grant.created_at_ms),
            )
        return grant

    def delete(self, group_id: str) -> bool:
        with self._db.transaction() as conn:
            done = conn.execute("DELETE FROM ai_grants WHERE group_id = ?", (group_id,))
        return done.rowcount > 0
