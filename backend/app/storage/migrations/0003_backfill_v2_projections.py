"""0003_backfill_v2_projections.py

Backfills v2 projection columns/tables (`message_variants.member_key/ts_ms/seq_num`,
`message_at_targets`, and `member_import_profiles`) for databases upgraded from 0001
(including databases that already executed 0002 without backfilling).
"""

from __future__ import annotations

import sqlite3
from typing import Any

import orjson

from app.domain.ids import make_member_key
from app.storage.codec import decompress_message


def _append_import_diagnostic(
    conn: sqlite3.Connection,
    import_id: str,
    key: str,
    note: str,
) -> None:
    row = conn.execute(
        "SELECT diagnostics_json FROM imports WHERE import_id = ?", (import_id,)
    ).fetchone()
    if row is None:
        return
    try:
        diag: dict[str, Any] = (
            orjson.loads(str(row["diagnostics_json"])) if row["diagnostics_json"] else {}
        )
    except Exception:
        diag = {}
    if not isinstance(diag, dict):
        diag = {}
    bucket = diag.setdefault(key, [])
    if isinstance(bucket, list) and note not in bucket:
        bucket.append(note)
    conn.execute(
        "UPDATE imports SET diagnostics_json = ? WHERE import_id = ?",
        (orjson.dumps(diag).decode("utf-8"), import_id),
    )


def _extract_at_targets_from_elements(
    conn: sqlite3.Connection,
    group_id: str,
    msg_id: str,
    variant_hash: str,
) -> set[str]:
    targets: set[str] = set()
    rows = conn.execute(
        """
        SELECT target_uid, payload_json
        FROM message_elements
        WHERE group_id = ? AND msg_id = ? AND variant_hash = ? AND elem_type = 'at'
        """,
        (group_id, msg_id, variant_hash),
    ).fetchall()
    for r in rows:
        t_uid = str(r["target_uid"]).strip() if r["target_uid"] is not None else ""
        t_uin = ""
        if r["payload_json"]:
            try:
                extra = orjson.loads(str(r["payload_json"]))
                if isinstance(extra, dict):
                    raw_uin = extra.get("target_uin") or extra.get("uin")
                    if raw_uin is not None:
                        t_uin = str(raw_uin).strip()
            except Exception:
                pass
        if t_uid.lower() in {"all", "0"}:
            continue
        if t_uid or t_uin:
            targets.add(str(make_member_key(t_uid or None, t_uin or None)))

    # Also recover any pre-existing via_at targets stored in legacy interactions rows.
    inter_rows = conn.execute(
        """
        SELECT to_member
        FROM interactions
        WHERE group_id = ? AND msg_id = ? AND variant_hash = ? AND via_at = 1
        """,
        (group_id, msg_id, variant_hash),
    ).fetchall()
    for r in inter_rows:
        tm = str(r["to_member"]).strip()
        if tm and tm != "unknown:anonymous":
            targets.add(tm)

    return targets


def upgrade(conn: sqlite3.Connection) -> None:
    """Backfill message_variants scalars, message_at_targets, and member_import_profiles."""
    # 1. Backfill message_variants scalar columns and message_at_targets.
    var_rows = conn.execute(
        """
        SELECT group_id, msg_id, variant_hash, normalized_payload_zstd,
               member_key, ts_ms, seq_num, first_import_id
        FROM message_variants
        """
    ).fetchall()

    for row in var_rows:
        gid = str(row["group_id"])
        mid = str(row["msg_id"])
        vh = str(row["variant_hash"])
        cur_mk = str(row["member_key"] or "")
        cur_ts = int(row["ts_ms"] or 0)
        cur_seq = row["seq_num"]
        first_imp = str(row["first_import_id"] or "")

        at_targets: set[str] = set()
        new_mk = cur_mk
        new_ts = cur_ts
        new_seq = cur_seq
        payload_ok = False

        blob = row["normalized_payload_zstd"]
        if blob:
            try:
                msg = decompress_message(bytes(blob))
                payload_ok = True
                if not new_mk:
                    new_mk = str(msg.member_key)
                if new_ts == 0:
                    new_ts = int(msg.ts_ms)
                if new_seq is None:
                    new_seq = msg.seq_num
                for ak in msg.at_member_keys:
                    at_targets.add(str(ak))
            except Exception:
                payload_ok = False

        if not new_mk or new_ts == 0:
            msg_row = conn.execute(
                "SELECT member_key, ts_ms, seq_num FROM messages WHERE group_id = ? AND msg_id = ?",
                (gid, mid),
            ).fetchone()
            if msg_row is not None:
                if not new_mk:
                    new_mk = str(msg_row["member_key"] or "")
                if new_ts == 0:
                    new_ts = int(msg_row["ts_ms"] or 0)
                if new_seq is None:
                    new_seq = msg_row["seq_num"]

        if not at_targets:
            at_targets.update(_extract_at_targets_from_elements(conn, gid, mid, vh))
        if not payload_ok and (not new_mk or new_ts == 0) and first_imp:
            _append_import_diagnostic(
                conn,
                first_imp,
                "migration_0003_warnings",
                f"Variant ({mid}, {vh[:8]}) payload unreadable; could not recover full metadata",
            )

        if new_mk != cur_mk or new_ts != cur_ts or new_seq != cur_seq:
            conn.execute(
                """
                UPDATE message_variants
                SET member_key = ?, ts_ms = ?, seq_num = ?
                WHERE group_id = ? AND msg_id = ? AND variant_hash = ?
                """,
                (new_mk, new_ts, new_seq, gid, mid, vh),
            )

        if at_targets:
            conn.executemany(
                """
                INSERT OR IGNORE INTO message_at_targets(
                    group_id, msg_id, variant_hash, target_member_key
                ) VALUES (?, ?, ?, ?)
                """,
                [(gid, mid, vh, target) for target in sorted(at_targets)],
            )

    # 2. Backfill member_import_profiles for all (group_id, member_key, import_id) pairs.
    observed_pairs = conn.execute(
        """
        SELECT
            ms.group_id,
            mv.member_key,
            ms.import_id,
            MIN(mv.ts_ms) AS first_ts,
            MAX(mv.ts_ms) AS last_ts
        FROM message_sources ms
        JOIN message_variants mv
          ON mv.group_id = ms.group_id
         AND mv.msg_id = ms.msg_id
         AND mv.variant_hash = ms.variant_hash
        WHERE mv.member_key != ''
        GROUP BY ms.group_id, mv.member_key, ms.import_id
        """
    ).fetchall()

    for pair in observed_pairs:
        gid = str(pair["group_id"])
        mk = str(pair["member_key"])
        imp_id = str(pair["import_id"])

        exists = conn.execute(
            """
            SELECT 1 FROM member_import_profiles
            WHERE group_id = ? AND member_key = ? AND import_id = ?
            """,
            (gid, mk, imp_id),
        ).fetchone()
        if exists is not None:
            continue

        obs_rows = conn.execute(
            """
            SELECT field_type, value
            FROM member_observations
            WHERE group_id = ? AND member_key = ? AND import_id = ?
            ORDER BY last_msg_ts_ms DESC, rowid DESC
            """,
            (gid, mk, imp_id),
        ).fetchall()
        obs_latest: dict[str, str] = {}
        for orow in obs_rows:
            ft = str(orow["field_type"])
            if ft not in obs_latest:
                obs_latest[ft] = str(orow["value"])

        mem_row = conn.execute(
            """
            SELECT uid, uin, latest_group_card, latest_nickname, latest_title,
                   is_bot_candidate, bot_signals_json
            FROM members
            WHERE group_id = ? AND member_key = ?
            """,
            (gid, mk),
        ).fetchone()

        uid = mem_row["uid"] if mem_row is not None else (mk[4:] if mk.startswith("uid:") else None)
        uin = mem_row["uin"] if mem_row is not None else (mk[4:] if mk.startswith("uin:") else None)
        card = obs_latest.get("group_card")
        nick = obs_latest.get("nickname")
        title = obs_latest.get("title")
        used_fallback = False

        if mem_row is not None:
            if card is None and mem_row["latest_group_card"] is not None:
                card = str(mem_row["latest_group_card"])
                used_fallback = True
            if nick is None and mem_row["latest_nickname"] is not None:
                nick = str(mem_row["latest_nickname"])
                used_fallback = True
            if title is None and mem_row["latest_title"] is not None:
                title = str(mem_row["latest_title"])
                used_fallback = True

        is_bot_cand = int(mem_row["is_bot_candidate"]) if mem_row is not None else 0
        bot_sig = str(mem_row["bot_signals_json"]) if mem_row is not None else "[]"

        conn.execute(
            """
            INSERT OR IGNORE INTO member_import_profiles(
                group_id, member_key, import_id, uid, uin,
                latest_group_card, latest_nickname, latest_title,
                is_bot_candidate, bot_signals_json,
                first_msg_ts_ms, last_msg_ts_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                gid,
                mk,
                imp_id,
                uid,
                uin,
                card,
                nick,
                title,
                is_bot_cand,
                bot_sig,
                int(pair["first_ts"] or 0),
                int(pair["last_ts"] or 0),
            ),
        )
        if used_fallback:
            _append_import_diagnostic(
                conn,
                imp_id,
                "migration_0003_warnings",
                "Backfilled missing per-import member observations from group-level members table",
            )
