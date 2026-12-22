"""Materialized explicit-interaction edges: per-import build and post-delete rebuild."""

from __future__ import annotations

import sqlite3

_CHUNK = 500


def materialize_import_interactions(conn: sqlite3.Connection, group_id: str, import_id: str) -> int:
    """Build deduplicated edges for one import purely in SQL (idempotent, import-scoped)."""
    cur = conn.execute(
        """
        WITH import_msgs AS (
            SELECT
                ms.msg_id,
                ms.variant_hash,
                mv.member_key,
                mv.ts_ms,
                mv.is_valid,
                mv.reply_to_msg_id
            FROM message_sources ms
            JOIN message_variants mv
              ON mv.group_id = ms.group_id
             AND mv.msg_id = ms.msg_id
             AND mv.variant_hash = ms.variant_hash
            WHERE ms.group_id = ? AND ms.import_id = ?
        ),
        import_uin_map AS (
            SELECT uin, member_key
            FROM member_import_profiles
            WHERE group_id = ? AND import_id = ? AND uin IS NOT NULL
        ),
        at_edges AS (
            SELECT
                im.msg_id,
                im.variant_hash,
                im.member_key AS from_member,
                COALESCE(m_uin.member_key, at_t.target_member_key) AS to_member,
                1 AS via_at,
                0 AS via_reply,
                NULL AS latency_ms,
                NULL AS ref_msg_id
            FROM import_msgs im
            JOIN message_at_targets at_t
              ON at_t.group_id = ?
             AND at_t.msg_id = im.msg_id
             AND at_t.variant_hash = im.variant_hash
            LEFT JOIN import_uin_map m_uin
              ON at_t.target_member_key LIKE 'uin:%'
             AND m_uin.uin = SUBSTR(at_t.target_member_key, 5)
            WHERE im.is_valid = 1
        ),
        reply_edges AS (
            SELECT
                im.msg_id,
                im.variant_hash,
                im.member_key AS from_member,
                ref_im.member_key AS to_member,
                0 AS via_at,
                1 AS via_reply,
                CASE
                    WHEN im.ts_ms >= ref_im.ts_ms THEN im.ts_ms - ref_im.ts_ms
                    ELSE NULL
                END AS latency_ms,
                ref_im.msg_id AS ref_msg_id
            FROM import_msgs im
            JOIN import_msgs ref_im
              ON ref_im.msg_id = im.reply_to_msg_id
            WHERE im.is_valid = 1
              AND im.reply_to_msg_id IS NOT NULL
        ),
        combined AS (
            SELECT * FROM at_edges
            UNION ALL
            SELECT * FROM reply_edges
        )
        INSERT OR IGNORE INTO interactions(
            group_id, msg_id, variant_hash,
            from_member, to_member,
            via_at, via_reply, is_self, is_all,
            latency_ms, ref_msg_id
        )
        SELECT
            ?,
            msg_id,
            variant_hash,
            from_member,
            to_member,
            MAX(via_at),
            MAX(via_reply),
            0,
            0,
            MAX(latency_ms),
            MAX(ref_msg_id)
        FROM combined
        WHERE to_member != from_member
          AND to_member != 'unknown:anonymous'
        GROUP BY msg_id, variant_hash, from_member, to_member
        """,
        (group_id, import_id, group_id, import_id, group_id, group_id),
    )
    return cur.rowcount


def rebuild_shared_interactions(
    conn: sqlite3.Connection, group_id: str, affected_msg_ids: list[str]
) -> None:
    """Drop edges a deleted import contributed to shared variants and rebuild from survivors."""
    surviving: set[str] = set()
    for i in range(0, len(affected_msg_ids), _CHUNK):
        batch = affected_msg_ids[i : i + _CHUNK]
        ph = ",".join("?" for _ in batch)
        surviving.update(
            str(r["import_id"])
            for r in conn.execute(
                f"""
                SELECT DISTINCT import_id FROM message_sources
                WHERE group_id = ? AND msg_id IN ({ph})
                """,
                [group_id, *batch],
            )
        )
        conn.execute(
            f"DELETE FROM interactions WHERE group_id = ? AND msg_id IN ({ph})",
            [group_id, *batch],
        )
    for import_id in sorted(surviving):
        materialize_import_interactions(conn, group_id, import_id)
