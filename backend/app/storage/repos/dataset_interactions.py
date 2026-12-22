"""Dataset-scoped streaming interaction query (zero leakage from unselected imports)."""

from __future__ import annotations

from collections.abc import Iterator

from app.domain.entities import Dataset, InteractionEdge
from app.domain.enums import InteractionScope
from app.domain.ids import MemberKey, MsgId
from app.storage.db import SqliteDatabase
from app.storage.repos.reconcile import PRIORITY_ORDER_SQL


def iter_dataset_interactions(
    db: SqliteDatabase,
    dataset: Dataset,
    *,
    selected_cte: str,
    cte_params: list[object],
    win_sql: str,
    win_params: list[object],
    confirmed_bots: set[MemberKey],
    scope: InteractionScope,
) -> Iterator[InteractionEdge]:
    """Stream dataset-scoped deduplicated interactions purely via SQL (O(1) RAM)."""
    if not dataset.import_ids:
        return

    start_ts = dataset.start_ts_ms
    end_ts = dataset.end_ts_ms
    imp_placeholders = ",".join("?" for _ in dataset.import_ids)

    with db.read_connection() as conn:
        cur = conn.execute(
            f"""
            WITH {selected_cte},
            dataset_uin_map AS (
                SELECT uin, member_key
                FROM (
                    SELECT
                        p.uin,
                        p.member_key,
                        ROW_NUMBER() OVER (
                            PARTITION BY p.uin
                            ORDER BY {PRIORITY_ORDER_SQL}
                        ) AS rn
                    FROM member_import_profiles p
                    JOIN imports i ON i.import_id = p.import_id
                    WHERE p.group_id = ?
                      AND p.import_id IN ({imp_placeholders})
                      AND i.status = 'committed'
                      AND p.uin IS NOT NULL
                )
                WHERE rn = 1
            ),
            window_msgs AS (
                SELECT s.*
                FROM selected_msgs s
                WHERE s.is_valid = 1 AND {win_sql}
            ),
            at_edges AS (
                SELECT
                    wm.msg_id,
                    wm.ts_ms,
                    wm.seq_num,
                    wm.source_order,
                    wm.member_key AS from_member,
                    COALESCE(m_uin.member_key, at_t.target_member_key) AS to_member,
                    1 AS via_at,
                    0 AS via_reply,
                    NULL AS latency_ms,
                    0 AS cross_window
                FROM window_msgs wm
                JOIN message_at_targets at_t
                  ON at_t.group_id = wm.group_id
                 AND at_t.msg_id = wm.msg_id
                 AND at_t.variant_hash = wm.variant_hash
                LEFT JOIN dataset_uin_map m_uin
                  ON at_t.target_member_key LIKE 'uin:%'
                 AND m_uin.uin = SUBSTR(at_t.target_member_key, 5)
            ),
            reply_edges AS (
                SELECT
                    wm.msg_id,
                    wm.ts_ms,
                    wm.seq_num,
                    wm.source_order,
                    wm.member_key AS from_member,
                    ref_m.member_key AS to_member,
                    0 AS via_at,
                    1 AS via_reply,
                    CASE
                        WHEN wm.ts_ms >= ref_m.ts_ms THEN wm.ts_ms - ref_m.ts_ms
                        ELSE NULL
                    END AS latency_ms,
                    CASE
                        WHEN (? IS NOT NULL AND ref_m.ts_ms < ?)
                          OR (? IS NOT NULL AND ref_m.ts_ms > ?)
                        THEN 1
                        ELSE 0
                    END AS cross_window
                FROM window_msgs wm
                JOIN selected_msgs ref_m
                  ON ref_m.msg_id = wm.reply_to_msg_id
                WHERE wm.reply_to_msg_id IS NOT NULL
            ),
            combined AS (
                SELECT * FROM at_edges
                UNION ALL
                SELECT * FROM reply_edges
            )
            SELECT
                msg_id,
                from_member,
                to_member,
                MAX(via_at) AS via_at,
                MAX(via_reply) AS via_reply,
                MAX(latency_ms) AS latency_ms,
                MAX(cross_window) AS cross_window
            FROM combined
            WHERE to_member != from_member
              AND to_member != 'unknown:anonymous'
            GROUP BY msg_id, from_member, to_member
            ORDER BY
                MIN(ts_ms) ASC,
                CASE WHEN MIN(seq_num) IS NULL THEN 1 ELSE 0 END ASC,
                MIN(seq_num) ASC,
                MIN(source_order) ASC,
                msg_id ASC,
                to_member ASC
            """,
            [
                *cte_params,
                dataset.group_id,
                *dataset.import_ids,
                *win_params,
                start_ts,
                start_ts,
                end_ts,
                end_ts,
            ],
        )

        while batch := cur.fetchmany(1000):
            for row in batch:
                from_m = MemberKey(str(row["from_member"]))
                to_m = MemberKey(str(row["to_member"]))
                from_is_bot = from_m in confirmed_bots
                to_is_bot = to_m in confirmed_bots

                if scope == InteractionScope.HUMAN_ONLY and (from_is_bot or to_is_bot):
                    continue
                if scope == InteractionScope.BOT_HUMAN and (from_is_bot == to_is_bot):
                    continue
                if scope == InteractionScope.BOT_BOT and not (from_is_bot and to_is_bot):
                    continue

                via_reply = bool(row["via_reply"])
                yield InteractionEdge(
                    group_id=dataset.group_id,
                    msg_id=MsgId(str(row["msg_id"])),
                    from_member=from_m,
                    to_member=to_m,
                    via_at=bool(row["via_at"]),
                    via_reply=via_reply,
                    is_self=False,
                    is_all=False,
                    latency_ms=(
                        int(row["latency_ms"])
                        if via_reply and row["latency_ms"] is not None
                        else None
                    ),
                    cross_window=bool(row["cross_window"]) if via_reply else False,
                )
