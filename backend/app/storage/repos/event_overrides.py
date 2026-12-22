"""SQLite repository for persisted M2.3 event replay edits (rename/split/merge/exclude_relay)."""

from __future__ import annotations

import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Any

import orjson

from app.domain.ids import DatasetId
from app.storage.db import SqliteDatabase


@dataclass(frozen=True)
class EventOverrideRecord:
    override_id: str
    dataset_id: DatasetId
    action: str
    target_key: str
    payload: dict[str, Any]
    created_at_ms: int


def _row_to_override(row: sqlite3.Row) -> EventOverrideRecord:
    raw = orjson.loads(str(row["payload_json"] or "{}"))
    return EventOverrideRecord(
        override_id=str(row["override_id"]),
        dataset_id=DatasetId(str(row["dataset_id"])),
        action=str(row["action"]),
        target_key=str(row["target_key"]),
        payload=raw if isinstance(raw, dict) else {},
        created_at_ms=int(row["created_at_ms"]),
    )


class SqliteEventOverrideRepository:
    """Stores ordered manual edits to detected events and relay soft-edge exclusions."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def list_overrides(self, dataset_id: DatasetId) -> list[EventOverrideRecord]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM event_overrides
                WHERE dataset_id = ?
                ORDER BY created_at_ms ASC, rowid ASC
                """,
                (str(dataset_id),),
            ).fetchall()
            return [_row_to_override(r) for r in rows]

    def add_override(
        self,
        dataset_id: DatasetId,
        *,
        action: str,
        target_key: str,
        payload: dict[str, Any],
    ) -> EventOverrideRecord:
        oid = f"evo_{uuid.uuid4().hex[:12]}"
        now_ms = int(time.time() * 1000)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO event_overrides(
                    override_id, dataset_id, action, target_key, payload_json, created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    oid,
                    str(dataset_id),
                    action,
                    target_key,
                    orjson.dumps(payload).decode("utf-8"),
                    now_ms,
                ),
            )
            row = conn.execute(
                "SELECT * FROM event_overrides WHERE override_id = ?", (oid,)
            ).fetchone()
            assert row is not None
            return _row_to_override(row)

    def clear_overrides(self, dataset_id: DatasetId) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM event_overrides WHERE dataset_id = ?",
                (str(dataset_id),),
            )
            return cur.rowcount
