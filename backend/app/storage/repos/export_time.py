"""Transactional export-time confirmation with variant & observation re-arbitration (ADR-004 §3)."""

from __future__ import annotations

from app.domain.enums import ExportTimeSource, TimeConfidence
from app.domain.errors import NotFoundError
from app.domain.history import ExportTimeChange
from app.domain.ids import ImportId
from app.storage.db import SqliteDatabase
from app.storage.repos.groups import row_to_import
from app.storage.repos.pin_hygiene import capture_pin_variants, purge_stale_pins
from app.storage.repos.reconcile import (
    rebuild_surviving_member_profiles,
    refresh_group_name,
    rollback_affected_messages,
)


class SqliteExportTimeRepository:
    """Applies a trusted export time and re-derives everything that depends on source priority."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def last_message_ts(self, import_id: ImportId) -> int | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                """
                SELECT MAX(mv.ts_ms) AS t
                FROM message_sources ms
                JOIN message_variants mv
                  ON mv.group_id = ms.group_id AND mv.msg_id = ms.msg_id
                 AND mv.variant_hash = ms.variant_hash
                WHERE ms.import_id = ?
                """,
                (import_id,),
            ).fetchone()
        return int(row["t"]) if row is not None and row["t"] is not None else None

    def apply(
        self,
        import_id: ImportId,
        *,
        export_time_ms: int | None,
        source: ExportTimeSource,
        confidence: TimeConfidence,
        confirmed_at_ms: int | None,
    ) -> ExportTimeChange:
        """Write the new time, then recompute canonical variants, profiles, and group name."""
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM imports WHERE import_id = ?", (import_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Import not found: {import_id}")
            group_id = str(row["group_id"])
            pin_baseline = capture_pin_variants(conn, group_id)
            # COALESCE on the source column keeps the very first provenance across re-corrections.
            conn.execute(
                """
                UPDATE imports
                SET original_export_time_ms = CASE
                        WHEN original_export_time_source IS NULL THEN export_time_ms
                        ELSE original_export_time_ms END,
                    original_export_time_confidence =
                        COALESCE(original_export_time_confidence, export_time_confidence),
                    original_export_time_source =
                        COALESCE(original_export_time_source, export_time_source),
                    export_time_ms = ?,
                    export_time_source = ?,
                    export_time_confidence = ?,
                    export_time_confirmed_at_ms = ?
                WHERE import_id = ?
                """,
                (export_time_ms, source.value, confidence.value, confirmed_at_ms, import_id),
            )
            refreshed = conn.execute(
                """
                UPDATE member_observations
                SET observed_at_ms = ?, observed_time_source = ?, observed_time_confidence = ?
                WHERE import_id = ?
                """,
                (export_time_ms, source.value, confidence.value, import_id),
            ).rowcount

            shared = conn.execute(
                """
                SELECT m.msg_id, m.active_variant_hash
                FROM message_sources ms
                JOIN messages m ON m.group_id = ms.group_id AND m.msg_id = ms.msg_id
                WHERE ms.group_id = ? AND ms.import_id = ?
                  AND EXISTS (
                      SELECT 1 FROM message_sources o
                      WHERE o.group_id = ms.group_id AND o.msg_id = ms.msg_id
                        AND o.import_id != ms.import_id
                  )
                """,
                (group_id, import_id),
            ).fetchall()
            before = {str(r["msg_id"]): str(r["active_variant_hash"]) for r in shared}
            rollback_affected_messages(conn, group_id, list(before))
            changed = 0
            for msg_id, old_hash in before.items():
                now_row = conn.execute(
                    "SELECT active_variant_hash FROM messages WHERE group_id = ? AND msg_id = ?",
                    (group_id, msg_id),
                ).fetchone()
                if now_row is not None and str(now_row["active_variant_hash"]) != old_hash:
                    changed += 1

            removed_pins = purge_stale_pins(conn, group_id, pin_baseline)
            rebuild_surviving_member_profiles(conn, group_id)
            refresh_group_name(conn, group_id)
            conn.execute(
                "UPDATE groups SET identity_version = identity_version + 1 WHERE group_id = ?",
                (group_id,),
            )
            updated = conn.execute(
                "SELECT * FROM imports WHERE import_id = ?", (import_id,)
            ).fetchone()
            assert updated is not None
            return ExportTimeChange(
                record=row_to_import(updated),
                recalculated_message_count=len(before),
                changed_active_variant_count=changed,
                refreshed_observation_count=refreshed,
                removed_pin_count=removed_pins,
            )
