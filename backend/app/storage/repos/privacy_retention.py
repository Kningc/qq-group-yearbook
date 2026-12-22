"""Retain manual privacy overrides & scrub lists when members leave after import deletion."""

from __future__ import annotations

import sqlite3

import orjson

# A member is orphaned only when no surviving import carries them: losing arbitration in the
# merged `messages` table is not enough, single-import datasets still show the other variant.
ORPHAN_MEMBER_SQL = """
    members.member_key NOT IN (
        SELECT mv.member_key FROM message_variants mv WHERE mv.group_id = members.group_id
        UNION
        SELECT mp.member_key FROM member_import_profiles mp WHERE mp.group_id = members.group_id
    )
"""


def retain_privacy_overrides_for_departing_members(conn: sqlite3.Connection, group_id: str) -> None:
    """Persist hide/rename governance and account scrub tokens before orphan members are removed."""
    # Preserve privacy overrides & known account scrub lists for members leaving `members`
    # so surviving frozen reports never un-hide a member after source import deletion.
    doomed_members = conn.execute(
        f"""
        SELECT member_key, uid, uin, latest_group_card, latest_nickname,
               custom_display_name, hide_in_share, member_seq
        FROM members
        WHERE group_id = ?
          AND {ORPHAN_MEMBER_SQL}
        """,
        (group_id,),
    ).fetchall()
    plans_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'recap_plans'"
    ).fetchone()
    has_surviving_plans = (
        plans_tbl is not None
        and conn.execute(
            "SELECT 1 FROM recap_plans WHERE group_id = ? LIMIT 1", (group_id,)
        ).fetchone()
        is not None
    )

    for dm in doomed_members:
        mk = str(dm["member_key"])
        names = {
            str(v).strip()
            for v in (
                dm["custom_display_name"],
                dm["latest_group_card"],
                dm["latest_nickname"],
            )
            if v and str(v).strip()
        }
        accts = {str(v).strip() for v in (dm["uid"], dm["uin"]) if v and str(v).strip()}
        prev = conn.execute(
            """
            SELECT hide_in_share, hide_overridden, custom_display_name,
                   custom_name_overridden, known_names_json,
                   known_accounts_json, member_seq
            FROM member_privacy_overrides
            WHERE group_id = ? AND member_key = ?
            """,
            (group_id, mk),
        ).fetchone()
        has_manual_gov = (
            bool(dm["hide_in_share"])
            or dm["custom_display_name"] is not None
            or (
                prev is not None
                and (bool(prev["hide_overridden"]) or bool(prev["custom_name_overridden"]))
            )
        )
        # Only persist non-governance scrub tokens when surviving reports still need them.
        if not has_manual_gov and not (has_surviving_plans and accts):
            continue
        if prev is not None:
            names.update(
                str(x).strip()
                for x in orjson.loads(str(prev["known_names_json"] or "[]"))
                if isinstance(x, str) and x.strip()
            )
            accts.update(
                str(x).strip()
                for x in orjson.loads(str(prev["known_accounts_json"] or "[]"))
                if isinstance(x, str) and x.strip()
            )
            eff_hide_ov = 1 if bool(prev["hide_overridden"]) else 0
            eff_hide = (
                int(prev["hide_in_share"])
                if eff_hide_ov
                else max(int(prev["hide_in_share"]), int(dm["hide_in_share"]))
            )
            eff_overridden = 1 if bool(prev["custom_name_overridden"]) else 0
            eff_custom = (
                prev["custom_display_name"]
                if eff_overridden
                else (
                    dm["custom_display_name"]
                    if dm["custom_display_name"] is not None
                    else prev["custom_display_name"]
                )
            )
            eff_seq = int(prev["member_seq"]) or int(dm["member_seq"])
        else:
            eff_hide = int(dm["hide_in_share"])
            eff_hide_ov = 1 if bool(dm["hide_in_share"]) else 0
            eff_overridden = 1 if dm["custom_display_name"] is not None else 0
            eff_custom = dm["custom_display_name"]
            eff_seq = int(dm["member_seq"])
        conn.execute(
            """
            INSERT INTO member_privacy_overrides(
                group_id, member_key, hide_in_share, hide_overridden,
                custom_display_name, custom_name_overridden,
                known_names_json, known_accounts_json, member_seq, updated_at_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            ON CONFLICT(group_id, member_key) DO UPDATE SET
                hide_in_share = excluded.hide_in_share,
                hide_overridden = excluded.hide_overridden,
                custom_display_name = excluded.custom_display_name,
                custom_name_overridden = excluded.custom_name_overridden,
                known_names_json = excluded.known_names_json,
                known_accounts_json = excluded.known_accounts_json,
                member_seq = excluded.member_seq
            """,
            (
                group_id,
                mk,
                eff_hide,
                eff_hide_ov,
                eff_custom,
                eff_overridden,
                orjson.dumps(sorted(names)).decode("utf-8"),
                orjson.dumps(sorted(accts)).decode("utf-8"),
                eff_seq,
            ),
        )

    if not has_surviving_plans:
        # Sweep any non-manual auto-cached scrub rows when no reports survive
        conn.execute(
            """
            DELETE FROM member_privacy_overrides
            WHERE group_id = ?
              AND hide_in_share = 0
              AND hide_overridden = 0
              AND custom_display_name IS NULL
              AND custom_name_overridden = 0
            """,
            (group_id,),
        )
