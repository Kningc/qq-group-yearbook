"""Shared SQLite variant/member priority ordering and delete-rollback reconciliation helpers."""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Sequence

import orjson

from app.storage.codec import decompress_message

# Canonical variant/profile priority SQL snippet:
# Only high-confidence export_time_ms participates; weaker tiers use imported_at_ms, then the
# deterministic import_id fallback (ADR-004 §2.1).
PRIORITY_ORDER_SQL = """
    CASE WHEN i.export_time_confidence = 'high' THEN 1 ELSE 0 END DESC,
    CASE
        WHEN i.export_time_confidence = 'high' THEN COALESCE(i.export_time_ms, -1)
        ELSE -1
    END DESC,
    i.imported_at_ms DESC,
    i.import_id DESC
"""


def cleanup_datasets_for_deleted_import(
    conn: sqlite3.Connection,
    group_id: str,
    import_id: str,
    *,
    delete_frozen_plans: bool = False,
    quoting_plan_ids: Collection[str] = (),
) -> None:
    """Remove `import_id` from datasets, purge affected editing drafts, & handle frozen reports.

    A report is affected when its version pins list the import, or when `quoting_plan_ids` says it
    quotes the import although its pins do not (reports saved before sources were kept in step).
    """
    quoting_snapshots: set[str] = set()
    plans_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'recap_plans'"
    ).fetchone()
    snaps_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'analysis_snapshots'"
    ).fetchone()

    if plans_tbl is not None:
        plan_rows = conn.execute(
            """
            SELECT plan_id, status, snapshot_id, version_pins_json
            FROM recap_plans
            WHERE group_id = ?
            """,
            (group_id,),
        ).fetchall()
        for row in plan_rows:
            pins_raw = orjson.loads(str(row["version_pins_json"] or "{}"))
            imp_list = pins_raw.get("import_ids") if isinstance(pins_raw, dict) else None
            listed = isinstance(imp_list, list) and import_id in [str(x) for x in imp_list]
            if not listed and str(row["plan_id"]) not in quoting_plan_ids:
                continue
            quoting_snapshots.add(str(row["snapshot_id"]))
            if str(row["status"]) == "editing" or delete_frozen_plans:
                conn.execute("DELETE FROM recap_plans WHERE plan_id = ?", (row["plan_id"],))
                if row["snapshot_id"] is not None and snaps_tbl is not None:
                    still_used = conn.execute(
                        "SELECT 1 FROM recap_plans WHERE snapshot_id = ? LIMIT 1",
                        (row["snapshot_id"],),
                    ).fetchone()
                    if still_used is None:
                        conn.execute(
                            "DELETE FROM analysis_snapshots WHERE snapshot_id = ?",
                            (row["snapshot_id"],),
                        )
            else:
                # Frozen reports survive with explicit source_imports_removed marker
                conn.execute(
                    "UPDATE recap_plans SET source_imports_removed = 1 WHERE plan_id = ?",
                    (row["plan_id"],),
                )

    if snaps_tbl is not None:
        snap_rows = conn.execute(
            """
            SELECT snapshot_id, status, version_pins_json
            FROM analysis_snapshots
            WHERE group_id = ?
            """,
            (group_id,),
        ).fetchall()
        for row in snap_rows:
            pins_raw = orjson.loads(str(row["version_pins_json"] or "{}"))
            imp_list = pins_raw.get("import_ids") if isinstance(pins_raw, dict) else None
            listed = isinstance(imp_list, list) and import_id in [str(x) for x in imp_list]
            if not listed and str(row["snapshot_id"]) not in quoting_snapshots:
                continue
            if str(row["status"]) == "editing" or delete_frozen_plans:
                conn.execute(
                    "DELETE FROM analysis_snapshots WHERE snapshot_id = ?",
                    (row["snapshot_id"],),
                )
            else:
                conn.execute(
                    "UPDATE analysis_snapshots SET source_imports_removed = 1 "
                    "WHERE snapshot_id = ?",
                    (row["snapshot_id"],),
                )
        # Sweep any orphaned snapshots not referenced by any surviving plan
        if plans_tbl is not None:
            conn.execute(
                """
                DELETE FROM analysis_snapshots
                WHERE group_id = ?
                  AND (status = 'editing' OR ? = 1)
                  AND NOT EXISTS (
                      SELECT 1 FROM recap_plans rp
                      WHERE rp.snapshot_id = analysis_snapshots.snapshot_id
                  )
                """,
                (group_id, int(delete_frozen_plans)),
            )

    ds_rows = conn.execute(
        "SELECT dataset_id, import_ids_json FROM datasets WHERE group_id = ?",
        (group_id,),
    ).fetchall()
    for ds_row in ds_rows:
        raw_ids = orjson.loads(str(ds_row["import_ids_json"] or "[]"))
        if not isinstance(raw_ids, list) or import_id not in raw_ids:
            continue
        remaining_ids = [str(i) for i in raw_ids if str(i) != import_id]
        if not remaining_ids:
            conn.execute("DELETE FROM datasets WHERE dataset_id = ?", (ds_row["dataset_id"],))
        else:
            conn.execute(
                "UPDATE datasets SET import_ids_json = ? WHERE dataset_id = ?",
                (orjson.dumps(remaining_ids).decode("utf-8"), ds_row["dataset_id"]),
            )


def rollback_affected_messages(
    conn: sqlite3.Connection,
    group_id: str,
    affected_msg_ids: list[str],
) -> None:
    """Restore canonical `messages` rows for surviving messages to their best committed variant."""
    for msg_id in affected_msg_ids:
        best = conn.execute(
            f"""
            SELECT ms.variant_hash, ms.source_order, mv.normalized_payload_zstd
            FROM message_sources ms
            JOIN imports i ON i.import_id = ms.import_id
            JOIN message_variants mv
              ON mv.group_id = ms.group_id
             AND mv.msg_id = ms.msg_id
             AND mv.variant_hash = ms.variant_hash
            WHERE ms.group_id = ? AND ms.msg_id = ? AND i.status = 'committed'
            ORDER BY {PRIORITY_ORDER_SQL}
            LIMIT 1
            """,
            (group_id, msg_id),
        ).fetchone()
        if best is None:
            continue

        restored = decompress_message(bytes(best["normalized_payload_zstd"]))
        conn.execute(
            """
            UPDATE messages
            SET active_variant_hash = ?,
                seq_raw = ?,
                seq_num = ?,
                source_order = ?,
                ts_ms = ?,
                member_key = ?,
                raw_type = ?,
                is_system = ?,
                is_recalled = ?,
                is_valid = ?,
                has_text_elem = ?,
                has_markdown_elem = ?,
                has_analyzable_text = ?,
                clean_text = ?,
                char_count = ?,
                reply_to_msg_id = ?
            WHERE group_id = ? AND msg_id = ?
            """,
            (
                str(best["variant_hash"]),
                restored.seq_raw,
                restored.seq_num,
                int(best["source_order"]),
                restored.ts_ms,
                restored.member_key,
                restored.raw_type,
                int(restored.is_system),
                int(restored.is_recalled),
                int(restored.is_valid),
                int(restored.has_text_elem),
                int(restored.has_markdown_elem),
                int(restored.has_analyzable_text),
                restored.clean_text,
                restored.char_count,
                restored.reply_to_msg_id,
                group_id,
                msg_id,
            ),
        )

        distinct_variants = conn.execute(
            """
            SELECT COUNT(DISTINCT variant_hash) AS cnt
            FROM message_sources
            WHERE group_id = ? AND msg_id = ?
            """,
            (group_id, msg_id),
        ).fetchone()
        if distinct_variants is not None and int(distinct_variants["cnt"]) <= 1:
            conn.execute(
                """
                UPDATE message_sources
                SET conflict_flag = 0, conflict_detail_json = '{}'
                WHERE group_id = ? AND msg_id = ?
                """,
                (group_id, msg_id),
            )


def rebuild_surviving_member_profiles(conn: sqlite3.Connection, group_id: str) -> None:
    """Rebuild surviving members' latest observed attributes while keeping governance settings."""
    surviving = conn.execute(
        "SELECT member_key FROM members WHERE group_id = ?", (group_id,)
    ).fetchall()
    for row in surviving:
        mk = str(row["member_key"])
        prof_rows = conn.execute(
            f"""
            SELECT p.uid, p.uin, p.latest_group_card, p.latest_nickname, p.latest_title,
                   p.is_bot_candidate, p.bot_signals_json
            FROM member_import_profiles p
            JOIN imports i ON i.import_id = p.import_id
            WHERE p.group_id = ? AND p.member_key = ? AND i.status = 'committed'
            ORDER BY {PRIORITY_ORDER_SQL}
            """,
            (group_id, mk),
        ).fetchall()
        if not prof_rows:
            continue

        uid = next((r["uid"] for r in prof_rows if r["uid"] is not None), None)
        uin = next((r["uin"] for r in prof_rows if r["uin"] is not None), None)
        card = next(
            (r["latest_group_card"] for r in prof_rows if r["latest_group_card"] is not None),
            None,
        )
        nick = next(
            (r["latest_nickname"] for r in prof_rows if r["latest_nickname"] is not None),
            None,
        )
        title = next(
            (r["latest_title"] for r in prof_rows if r["latest_title"] is not None),
            None,
        )
        merged_signals: set[str] = set()
        is_candidate = False
        for r in prof_rows:
            if bool(r["is_bot_candidate"]):
                is_candidate = True
            raw_s = orjson.loads(str(r["bot_signals_json"] or "[]"))
            if isinstance(raw_s, list):
                merged_signals.update(str(x) for x in raw_s)

        conn.execute(
            """
            UPDATE members
            SET uid = ?,
                uin = ?,
                latest_group_card = ?,
                latest_nickname = ?,
                latest_title = ?,
                is_bot_candidate = ?,
                bot_signals_json = ?
            WHERE group_id = ? AND member_key = ?
            """,
            (
                uid,
                uin,
                card,
                nick,
                title,
                int(is_candidate),
                orjson.dumps(sorted(merged_signals)).decode("utf-8"),
                group_id,
                mk,
            ),
        )


def reassign_variant_first_import(
    conn: sqlite3.Connection, group_id: str, deleted_import_id: str
) -> None:
    """Point surviving variants first seen in a deleted import at their earliest live source."""
    conn.execute(
        """
        UPDATE message_variants
        SET first_import_id = (
            SELECT ms.import_id
            FROM message_sources ms
            JOIN imports i ON i.import_id = ms.import_id
            WHERE ms.group_id = message_variants.group_id
              AND ms.msg_id = message_variants.msg_id
              AND ms.variant_hash = message_variants.variant_hash
            ORDER BY i.imported_at_ms ASC, i.import_id ASC
            LIMIT 1
        )
        WHERE group_id = ? AND first_import_id = ?
        """,
        (group_id, deleted_import_id),
    )


def refresh_group_name(conn: sqlite3.Connection, group_id: str) -> None:
    """Set the group's display name to the one observed by its highest-priority import."""
    row = conn.execute(
        f"""
        SELECT i.observed_group_name AS name FROM imports i
        WHERE i.group_id = ? AND i.status = 'committed'
          AND i.observed_group_name IS NOT NULL AND i.observed_group_name != ''
        ORDER BY {PRIORITY_ORDER_SQL}
        LIMIT 1
        """,
        (group_id,),
    ).fetchone()
    if row is not None:
        conn.execute(
            "UPDATE groups SET group_name = ? WHERE group_id = ?", (str(row["name"]), group_id)
        )


def effective_variants(
    conn: sqlite3.Connection,
    group_id: str,
    import_ids: Sequence[str],
    msg_ids: Sequence[str],
    *,
    start_ts_ms: int | None = None,
    end_ts_ms: int | None = None,
) -> dict[str, str]:
    """Return `{msg_id: winning variant_hash}` among the selected committed imports.

    The winner is chosen first; messages whose winner lies outside the time window are left out.
    """
    result: dict[str, str] = {}
    if not import_ids:
        return result
    imp_ph = ",".join("?" for _ in import_ids)
    for i in range(0, len(msg_ids), 400):
        batch = msg_ids[i : i + 400]
        ph = ",".join("?" for _ in batch)
        for r in conn.execute(
            f"""
            SELECT msg_id, variant_hash, ts_ms FROM (
                SELECT ms.msg_id, ms.variant_hash, mv.ts_ms,
                       ROW_NUMBER() OVER (
                           PARTITION BY ms.msg_id ORDER BY {PRIORITY_ORDER_SQL}
                       ) AS rn
                FROM message_sources ms
                JOIN imports i ON i.import_id = ms.import_id
                JOIN message_variants mv
                  ON mv.group_id = ms.group_id AND mv.msg_id = ms.msg_id
                 AND mv.variant_hash = ms.variant_hash
                WHERE ms.group_id = ? AND ms.import_id IN ({imp_ph})
                  AND ms.msg_id IN ({ph}) AND i.status = 'committed'
            ) WHERE rn = 1
            """,
            [group_id, *import_ids, *batch],
        ):
            ts = int(r["ts_ms"])
            if (start_ts_ms is None or ts >= start_ts_ms) and (
                end_ts_ms is None or ts <= end_ts_ms
            ):
                result[str(r["msg_id"])] = str(r["variant_hash"])
    return result
