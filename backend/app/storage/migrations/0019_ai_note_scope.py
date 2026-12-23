"""0019_ai_note_scope.py

A dataset can cover only part of the time. What the AI writes about a person or a word then
describes that part, so it is stored next to the text about the whole record instead of over it.
"""

from __future__ import annotations

import sqlite3

import orjson

from app.domain.ai_models import AiKind, note_scope


def upgrade(conn: sqlite3.Connection) -> None:
    conn.execute("ALTER TABLE ai_notes RENAME TO ai_notes_old")
    conn.execute(
        """
        CREATE TABLE ai_notes (
            group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            target_id TEXT NOT NULL,
            scope TEXT NOT NULL,
            import_ids_json TEXT NOT NULL,
            note_json TEXT NOT NULL,
            updated_at_ms INTEGER NOT NULL,
            PRIMARY KEY(group_id, kind, target_id, scope)
        )
        """
    )
    for row in conn.execute("SELECT * FROM ai_notes_old").fetchall():
        start, end = orjson.loads(str(row["note_json"])).get("window") or (None, None)
        conn.execute(
            "INSERT INTO ai_notes VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                row["group_id"],
                row["kind"],
                row["target_id"],
                note_scope(AiKind(row["kind"]), (start, end)),
                row["import_ids_json"],
                row["note_json"],
                row["updated_at_ms"],
            ),
        )
    conn.execute("DROP TABLE ai_notes_old")
