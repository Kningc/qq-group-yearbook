"""SQLite repository for user-pinned highlights and memory archaeology items."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence

import orjson

from app.domain.entities import PinnedHighlight
from app.domain.ids import DatasetId, GroupId, ImportId, MsgId
from app.storage.db import SqliteDatabase


def _row_to_pin(row: sqlite3.Row) -> PinnedHighlight:
    msg_ids_raw = orjson.loads(str(row["msg_ids_json"] or "[]"))
    meta_raw = orjson.loads(str(row["metadata_json"] or "{}"))
    return PinnedHighlight(
        pin_id=str(row["pin_id"]),
        group_id=GroupId(str(row["group_id"])),
        dataset_id=DatasetId(str(row["dataset_id"])),
        source_type=str(row["source_type"]),
        title=str(row["title"]),
        summary=str(row["summary"]),
        start_ts_ms=int(row["start_ts_ms"]),
        end_ts_ms=int(row["end_ts_ms"]),
        anchor_msg_id=MsgId(str(row["anchor_msg_id"]))
        if row["anchor_msg_id"] is not None
        else None,
        msg_ids=tuple(MsgId(str(x)) for x in msg_ids_raw) if isinstance(msg_ids_raw, list) else (),
        metadata_json=meta_raw if isinstance(meta_raw, dict) else {},
        created_at_ms=int(row["created_at_ms"]),
        scope_import_ids=(
            tuple(ImportId(str(i)) for i in orjson.loads(str(row["scope_import_ids_json"])))
            if row["scope_import_ids_json"] is not None
            else None
        ),
    )


class SqlitePinRepository:
    """Persists dataset-scoped pinned highlights / memory moments for Recap Studio & M5 AI."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def list_pins(self, dataset_id: DatasetId) -> list[PinnedHighlight]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM pinned_highlights
                WHERE dataset_id = ?
                ORDER BY created_at_ms DESC, pin_id ASC
                """,
                (str(dataset_id),),
            ).fetchall()
            return [_row_to_pin(r) for r in rows]

    def list_group_pins(self, group_id: GroupId) -> list[PinnedHighlight]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM pinned_highlights WHERE group_id = ?", (str(group_id),)
            ).fetchall()
        return [_row_to_pin(r) for r in rows]

    def variant_imports(
        self, group_id: GroupId, import_ids: Sequence[ImportId], variants: Mapping[MsgId, str]
    ) -> dict[MsgId, list[str]]:
        """Which of `import_ids` carry exactly the given variant of each message."""
        out: dict[MsgId, list[str]] = {}
        with self._db.read_connection() as conn:
            for msg_id, variant_hash in variants.items():
                rows = conn.execute(
                    """
                    SELECT import_id FROM message_sources
                    WHERE group_id = ? AND msg_id = ? AND variant_hash = ?
                    """,
                    (str(group_id), str(msg_id), variant_hash),
                ).fetchall()
                carriers = {str(r["import_id"]) for r in rows}
                out[msg_id] = [str(i) for i in import_ids if str(i) in carriers]
        return out

    def add_pin(self, pin: PinnedHighlight) -> PinnedHighlight:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO pinned_highlights(
                    pin_id, group_id, dataset_id, source_type, title, summary,
                    start_ts_ms, end_ts_ms, anchor_msg_id, msg_ids_json,
                    metadata_json, created_at_ms, scope_import_ids_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    (SELECT import_ids_json FROM datasets WHERE dataset_id = ?))
                """,
                (
                    pin.pin_id,
                    str(pin.group_id),
                    str(pin.dataset_id),
                    pin.source_type,
                    pin.title,
                    pin.summary,
                    pin.start_ts_ms,
                    pin.end_ts_ms,
                    str(pin.anchor_msg_id) if pin.anchor_msg_id is not None else None,
                    orjson.dumps([str(m) for m in pin.msg_ids]).decode("utf-8"),
                    orjson.dumps(pin.metadata_json).decode("utf-8"),
                    pin.created_at_ms,
                    str(pin.dataset_id),
                ),
            )
        return pin

    def delete_pin(self, dataset_id: DatasetId, pin_id: str) -> bool:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM pinned_highlights WHERE dataset_id = ? AND pin_id = ?",
                (str(dataset_id), pin_id),
            )
            return cur.rowcount > 0
