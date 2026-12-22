"""SQLite repository for groups, two-phase imports, staging recovery, and lossless deletion."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Collection, Sequence
from typing import Any

import orjson

from app.domain.entities import Group, ImportRecord
from app.domain.enums import ExportTimeSource, ImportStatus, SourceType, TimeConfidence
from app.domain.errors import NotFoundError
from app.domain.ids import GroupId, ImportId
from app.storage.db import SqliteDatabase
from app.storage.repos.group_purge import purge_ai_for_import, purge_unused_captions
from app.storage.repos.interaction_edges import rebuild_shared_interactions
from app.storage.repos.pin_hygiene import capture_pin_variants, purge_stale_pins
from app.storage.repos.privacy_retention import (
    ORPHAN_MEMBER_SQL,
    retain_privacy_overrides_for_departing_members,
)
from app.storage.repos.reconcile import (
    PRIORITY_ORDER_SQL,
    cleanup_datasets_for_deleted_import,
    reassign_variant_first_import,
    rebuild_surviving_member_profiles,
    refresh_group_name,
    rollback_affected_messages,
)

__all__ = ["PRIORITY_ORDER_SQL", "SqliteGroupRepository", "row_to_import"]


def _row_to_group(row: sqlite3.Row) -> Group:
    return Group(
        group_id=GroupId(str(row["group_id"])),
        peer_uid=str(row["peer_uid"]),
        group_name=str(row["group_name"]),
        timezone=str(row["timezone"]),
        lexicon_version=int(row["lexicon_version"]),
        bot_roster_version=int(row["bot_roster_version"]),
        identity_version=int(row["identity_version"]),
        created_at_ms=int(row["created_at_ms"]),
    )


def row_to_import(row: sqlite3.Row) -> ImportRecord:
    diag = orjson.loads(str(row["diagnostics_json"])) if row["diagnostics_json"] else {}
    return ImportRecord(
        import_id=ImportId(str(row["import_id"])),
        group_id=GroupId(str(row["group_id"])),
        source_type=SourceType(str(row["source_type"])),
        source_label=str(row["source_label"]),
        export_time_ms=int(row["export_time_ms"]) if row["export_time_ms"] is not None else None,
        export_time_source=ExportTimeSource(str(row["export_time_source"])),
        export_time_confidence=TimeConfidence(str(row["export_time_confidence"])),
        manifest_hash=str(row["manifest_hash"]),
        resource_root=str(row["resource_root"]) if row["resource_root"] is not None else None,
        input_record_count=int(row["input_record_count"]),
        parsed_record_count=int(row["parsed_record_count"]),
        duplicate_record_count=int(row["duplicate_record_count"]),
        status=ImportStatus(str(row["status"])),
        diagnostics_json=diag if isinstance(diag, dict) else {},
        imported_at_ms=int(row["imported_at_ms"]),
        observed_group_name=row["observed_group_name"],
        original_export_time_ms=row["original_export_time_ms"],
        original_export_time_source=(
            ExportTimeSource(str(row["original_export_time_source"]))
            if row["original_export_time_source"] is not None
            else None
        ),
        original_export_time_confidence=(
            TimeConfidence(str(row["original_export_time_confidence"]))
            if row["original_export_time_confidence"] is not None
            else None
        ),
        export_time_confirmed_at_ms=row["export_time_confirmed_at_ms"],
    )


class SqliteGroupRepository:
    """Manages groups, two-phase imports, staging cleanup, and lossless rollback on delete."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def get_or_create_group(self, peer_uid: str, group_name: str, now_ms: int) -> Group:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM groups WHERE peer_uid = ?", (peer_uid,)).fetchone()
            if row is not None:
                return _row_to_group(row)

            group_id = f"grp_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO groups(
                    group_id, peer_uid, group_name, timezone,
                    lexicon_version, bot_roster_version, identity_version, created_at_ms
                ) VALUES (?, ?, ?, 'Asia/Shanghai', 1, 1, 1, ?)
                """,
                (group_id, peer_uid, group_name, now_ms),
            )
            created = conn.execute(
                "SELECT * FROM groups WHERE group_id = ?", (group_id,)
            ).fetchone()
            assert created is not None
            return _row_to_group(created)

    def get_group(self, group_id: GroupId) -> Group | None:
        with self._db.read_connection() as conn:
            row = conn.execute("SELECT * FROM groups WHERE group_id = ?", (group_id,)).fetchone()
            return _row_to_group(row) if row is not None else None

    def get_group_for_imports(
        self, group_id: GroupId, import_ids: Sequence[ImportId]
    ) -> Group | None:
        """Return the group with the name observed by the selected imports only (isolation)."""
        group = self.get_group(group_id)
        if group is None or not import_ids:
            return group
        ph = ",".join("?" for _ in import_ids)
        with self._db.read_connection() as conn:
            row = conn.execute(
                f"""
                SELECT i.observed_group_name AS name FROM imports i
                WHERE i.group_id = ? AND i.import_id IN ({ph})
                  AND i.status = 'committed' AND i.observed_group_name IS NOT NULL
                ORDER BY {PRIORITY_ORDER_SQL}
                LIMIT 1
                """,
                [group_id, *import_ids],
            ).fetchone()
        if row is None:
            return group
        return group.model_copy(update={"group_name": str(row["name"])})

    def list_groups(self) -> list[Group]:
        with self._db.read_connection() as conn:
            rows = conn.execute("SELECT * FROM groups ORDER BY created_at_ms DESC").fetchall()
            return [_row_to_group(r) for r in rows]

    def bump_version(self, group_id: GroupId, column: str) -> None:
        if column not in {"lexicon_version", "bot_roster_version", "identity_version"}:
            raise ValueError(f"Unsupported version column: {column}")
        with self._db.transaction() as conn:
            conn.execute(
                f"UPDATE groups SET {column} = {column} + 1 WHERE group_id = ?",
                (group_id,),
            )

    def create_staging_import(self, record: ImportRecord) -> ImportRecord:
        with self._db.transaction() as conn:
            prev = conn.execute(
                "SELECT MAX(imported_at_ms) AS max_ts FROM imports WHERE group_id = ?",
                (record.group_id,),
            ).fetchone()
            max_ts = int(prev["max_ts"]) if prev is not None and prev["max_ts"] is not None else 0
            effective_imported_at = max(record.imported_at_ms, max_ts + 1)

            conn.execute(
                """
                INSERT INTO imports(
                    import_id, group_id, source_type, source_label,
                    export_time_ms, export_time_source, export_time_confidence,
                    manifest_hash, resource_root,
                    input_record_count, parsed_record_count, duplicate_record_count,
                    status, diagnostics_json, imported_at_ms, observed_group_name,
                    original_export_time_ms, original_export_time_source,
                    original_export_time_confidence, export_time_confirmed_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.import_id,
                    record.group_id,
                    record.source_type.value,
                    record.source_label,
                    record.export_time_ms,
                    record.export_time_source.value,
                    record.export_time_confidence.value,
                    record.manifest_hash,
                    record.resource_root,
                    record.input_record_count,
                    record.parsed_record_count,
                    record.duplicate_record_count,
                    ImportStatus.STAGING.value,
                    orjson.dumps(record.diagnostics_json).decode("utf-8"),
                    effective_imported_at,
                    record.observed_group_name,
                    record.original_export_time_ms,
                    record.original_export_time_source,
                    record.original_export_time_confidence,
                    record.export_time_confirmed_at_ms,
                ),
            )
            row = conn.execute(
                "SELECT * FROM imports WHERE import_id = ?", (record.import_id,)
            ).fetchone()
            assert row is not None
            return row_to_import(row)

    def commit_import(
        self,
        import_id: ImportId,
        input_record_count: int,
        parsed_record_count: int,
        duplicate_record_count: int,
        diagnostics: dict[str, Any],
    ) -> ImportRecord:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE imports
                SET status = ?,
                    input_record_count = ?,
                    parsed_record_count = ?,
                    duplicate_record_count = ?,
                    diagnostics_json = ?
                WHERE import_id = ?
                """,
                (
                    ImportStatus.COMMITTED.value,
                    input_record_count,
                    parsed_record_count,
                    duplicate_record_count,
                    orjson.dumps(diagnostics).decode("utf-8"),
                    import_id,
                ),
            )
            row = conn.execute("SELECT * FROM imports WHERE import_id = ?", (import_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Import not found: {import_id}")
            refresh_group_name(conn, str(row["group_id"]))
            return row_to_import(row)

    def fail_import(self, import_id: ImportId, diagnostics: dict[str, Any]) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE imports
                SET status = ?, diagnostics_json = ?
                WHERE import_id = ?
                """,
                (
                    ImportStatus.FAILED.value,
                    orjson.dumps(diagnostics).decode("utf-8"),
                    import_id,
                ),
            )

    def get_import(self, import_id: ImportId) -> ImportRecord | None:
        with self._db.read_connection() as conn:
            row = conn.execute("SELECT * FROM imports WHERE import_id = ?", (import_id,)).fetchone()
            return row_to_import(row) if row is not None else None

    def list_imports(self, group_id: GroupId) -> list[ImportRecord]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM imports WHERE group_id = ? ORDER BY imported_at_ms DESC",
                (group_id,),
            ).fetchall()
            return [row_to_import(r) for r in rows]

    def list_staging_import_ids(self) -> list[ImportId]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT import_id FROM imports WHERE status = 'staging' ORDER BY imported_at_ms ASC"
            ).fetchall()
            return [ImportId(str(r["import_id"])) for r in rows]

    def prune_orphan_datasets(self) -> int:
        pruned = 0
        with self._db.transaction() as conn:
            valid_rows = conn.execute(
                "SELECT import_id FROM imports WHERE status = 'committed'"
            ).fetchall()
            valid_ids = {str(r["import_id"]) for r in valid_rows}

            ds_rows = conn.execute("SELECT dataset_id, import_ids_json FROM datasets").fetchall()
            for row in ds_rows:
                raw_ids = orjson.loads(str(row["import_ids_json"] or "[]"))
                if not isinstance(raw_ids, list):
                    continue
                kept = [str(i) for i in raw_ids if str(i) in valid_ids]
                if not kept:
                    conn.execute("DELETE FROM datasets WHERE dataset_id = ?", (row["dataset_id"],))
                    pruned += 1
                elif len(kept) != len(raw_ids):
                    conn.execute(
                        "UPDATE datasets SET import_ids_json = ? WHERE dataset_id = ?",
                        (orjson.dumps(kept).decode("utf-8"), row["dataset_id"]),
                    )
        return pruned

    def find_committed_by_manifest_hash(
        self,
        group_id: GroupId,
        manifest_hash: str,
    ) -> ImportRecord | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM imports
                WHERE group_id = ? AND manifest_hash = ? AND status = 'committed'
                LIMIT 1
                """,
                (group_id, manifest_hash),
            ).fetchone()
            return row_to_import(row) if row is not None else None

    def delete_import(
        self,
        import_id: ImportId,
        *,
        delete_frozen_plans: bool = False,
        quoting_plan_ids: Collection[str] = (),
    ) -> bool:
        """Delete an import, clean orphan datasets/variants/messages, and restore survivors.

        `quoting_plan_ids` names reports that quote this import without listing it as a source.
        """
        with self._db.transaction() as conn:
            imp_row = conn.execute(
                "SELECT group_id FROM imports WHERE import_id = ?", (import_id,)
            ).fetchone()
            if imp_row is None:
                return False
            group_id = str(imp_row["group_id"])

            affected_msg_rows = conn.execute(
                "SELECT msg_id FROM message_sources WHERE group_id = ? AND import_id = ?",
                (group_id, import_id),
            ).fetchall()
            affected_msg_ids = [str(r["msg_id"]) for r in affected_msg_rows]
            pin_baseline = capture_pin_variants(conn, group_id)

            purge_ai_for_import(conn, group_id, str(import_id))
            conn.execute("DELETE FROM imports WHERE import_id = ?", (import_id,))
            cleanup_datasets_for_deleted_import(
                conn,
                group_id,
                str(import_id),
                delete_frozen_plans=delete_frozen_plans,
                quoting_plan_ids=quoting_plan_ids,
            )

            for table in (
                "message_elements",
                "message_at_targets",
                "interactions",
                "search_variant_docs",
            ):
                conn.execute(
                    f"""
                    DELETE FROM {table}
                    WHERE group_id = ?
                      AND NOT EXISTS (
                          SELECT 1 FROM message_sources ms
                          WHERE ms.group_id = {table}.group_id
                            AND ms.msg_id = {table}.msg_id
                            AND ms.variant_hash = {table}.variant_hash
                      )
                    """,
                    (group_id,),
                )
            conn.execute(
                """
                DELETE FROM message_variants
                WHERE group_id = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM message_sources ms
                      WHERE ms.group_id = message_variants.group_id
                        AND ms.msg_id = message_variants.msg_id
                        AND ms.variant_hash = message_variants.variant_hash
                  )
                """,
                (group_id,),
            )
            conn.execute(
                """
                DELETE FROM messages
                WHERE group_id = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM message_sources ms
                      WHERE ms.group_id = messages.group_id
                        AND ms.msg_id = messages.msg_id
                  )
                """,
                (group_id,),
            )

            rollback_affected_messages(conn, group_id, affected_msg_ids)
            rebuild_shared_interactions(conn, group_id, affected_msg_ids)
            reassign_variant_first_import(conn, group_id, str(import_id))
            purge_stale_pins(conn, group_id, pin_baseline)
            purge_unused_captions(conn, group_id)

            retain_privacy_overrides_for_departing_members(conn, group_id)

            conn.execute(
                f"DELETE FROM members WHERE group_id = ? AND {ORPHAN_MEMBER_SQL}", (group_id,)
            )
            rebuild_surviving_member_profiles(conn, group_id)
            refresh_group_name(conn, group_id)

        return True
