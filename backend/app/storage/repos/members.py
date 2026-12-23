"""SQLite repository for members, per-import profiles, and observations (zero remark column)."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Sequence
from typing import Any

import orjson

from app.domain.entities import MemberObservation, MemberProfile
from app.domain.errors import NotFoundError
from app.domain.ids import GroupId, ImportId, MemberKey
from app.nlp.tokenizer import normalize_for_search
from app.storage.db import SqliteDatabase
from app.storage.repos.groups import PRIORITY_ORDER_SQL


def _row_to_member(row: sqlite3.Row) -> MemberProfile:
    raw_signals = orjson.loads(str(row["bot_signals_json"])) if row["bot_signals_json"] else []
    signals = tuple(str(s) for s in raw_signals) if isinstance(raw_signals, list) else ()
    return MemberProfile(
        group_id=GroupId(str(row["group_id"])),
        member_key=MemberKey(str(row["member_key"])),
        uid=str(row["uid"]) if row["uid"] is not None else None,
        uin=str(row["uin"]) if row["uin"] is not None else None,
        latest_group_card=(
            str(row["latest_group_card"]) if row["latest_group_card"] is not None else None
        ),
        latest_nickname=str(row["latest_nickname"]) if row["latest_nickname"] is not None else None,
        latest_title=str(row["latest_title"]) if row["latest_title"] is not None else None,
        custom_display_name=(
            str(row["custom_display_name"]) if row["custom_display_name"] is not None else None
        ),
        is_bot_candidate=bool(row["is_bot_candidate"]),
        bot_signals=signals,
        is_bot_confirmed=bool(row["is_bot_confirmed"]),
        hide_in_share=bool(row["hide_in_share"]),
        member_seq=int(row["member_seq"]),
    )


class SqliteMemberRepository:
    """Persists group-level member governance plus per-import isolated member profiles."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def upsert_members_and_observations(
        self,
        group_id: GroupId,
        import_id: ImportId,
        profiles: list[MemberProfile],
        observations: list[MemberObservation],
        *,
        member_ts_ranges: dict[MemberKey, tuple[int, int]] | None = None,
    ) -> None:
        with self._db.transaction() as conn:
            seq_row = conn.execute(
                "SELECT COALESCE(MAX(member_seq), 0) AS max_seq FROM members WHERE group_id = ?",
                (group_id,),
            ).fetchone()
            next_seq = int(seq_row["max_seq"]) + 1 if seq_row is not None else 1

            for prof in profiles:
                signals_json = orjson.dumps(list(prof.bot_signals)).decode("utf-8")
                first_ts, last_ts = (
                    member_ts_ranges[prof.member_key]
                    if member_ts_ranges and prof.member_key in member_ts_ranges
                    else (0, 0)
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO member_import_profiles(
                        group_id, member_key, import_id, uid, uin,
                        latest_group_card, latest_nickname, latest_title,
                        is_bot_candidate, bot_signals_json,
                        first_msg_ts_ms, last_msg_ts_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        group_id,
                        prof.member_key,
                        import_id,
                        prof.uid,
                        prof.uin,
                        prof.latest_group_card,
                        prof.latest_nickname,
                        prof.latest_title,
                        int(prof.is_bot_candidate),
                        signals_json,
                        first_ts,
                        last_ts,
                    ),
                )

                existing = conn.execute(
                    "SELECT * FROM members WHERE group_id = ? AND member_key = ?",
                    (group_id, prof.member_key),
                ).fetchone()
                if existing is None:
                    ov = conn.execute(
                        """
                        SELECT hide_in_share, custom_display_name
                        FROM member_privacy_overrides
                        WHERE group_id = ? AND member_key = ?
                        """,
                        (group_id, prof.member_key),
                    ).fetchone()
                    init_hide = int(ov["hide_in_share"]) if ov is not None else 0
                    init_custom = ov["custom_display_name"] if ov is not None else None
                    conn.execute(
                        """
                        INSERT INTO members(
                            group_id, member_key, uid, uin,
                            latest_group_card, latest_nickname, latest_title,
                            custom_display_name, is_bot_candidate, bot_signals_json,
                            is_bot_confirmed, hide_in_share, member_seq
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                        """,
                        (
                            group_id,
                            prof.member_key,
                            prof.uid,
                            prof.uin,
                            prof.latest_group_card,
                            prof.latest_nickname,
                            prof.latest_title,
                            init_custom,
                            int(prof.is_bot_candidate),
                            signals_json,
                            init_hide,
                            next_seq,
                        ),
                    )
                    next_seq += 1
                else:
                    # Reconcile per-member latest attributes strictly across this member's sources.
                    prof_rows = conn.execute(
                        f"""
                        SELECT p.uid, p.uin, p.latest_group_card, p.latest_nickname,
                               p.latest_title, p.is_bot_candidate, p.bot_signals_json
                        FROM member_import_profiles p
                        JOIN imports i ON i.import_id = p.import_id
                        WHERE p.group_id = ?
                          AND p.member_key = ?
                          AND (i.status = 'committed' OR p.import_id = ?)
                        ORDER BY {PRIORITY_ORDER_SQL}
                        """,
                        (group_id, prof.member_key, import_id),
                    ).fetchall()
                    merged_signals: set[str] = set()
                    is_candidate = False
                    for r in prof_rows:
                        if bool(r["is_bot_candidate"]):
                            is_candidate = True
                        raw_s = orjson.loads(str(r["bot_signals_json"] or "[]"))
                        if isinstance(raw_s, list):
                            merged_signals.update(str(x) for x in raw_s)
                    new_uid = next((r["uid"] for r in prof_rows if r["uid"] is not None), None)
                    new_uin = next((r["uin"] for r in prof_rows if r["uin"] is not None), None)
                    new_card = next(
                        (
                            r["latest_group_card"]
                            for r in prof_rows
                            if r["latest_group_card"] is not None
                        ),
                        None,
                    )
                    new_nick = next(
                        (
                            r["latest_nickname"]
                            for r in prof_rows
                            if r["latest_nickname"] is not None
                        ),
                        None,
                    )
                    new_title = next(
                        (r["latest_title"] for r in prof_rows if r["latest_title"] is not None),
                        None,
                    )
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
                            new_uid,
                            new_uin,
                            new_card,
                            new_nick,
                            new_title,
                            int(is_candidate),
                            orjson.dumps(sorted(merged_signals)).decode("utf-8"),
                            group_id,
                            prof.member_key,
                        ),
                    )

            if observations:
                conn.executemany(
                    """
                    INSERT INTO member_observations(
                        group_id, member_key, import_id, field_type, value,
                        observed_at_ms, observed_time_source, observed_time_confidence,
                        first_msg_ts_ms, last_msg_ts_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(group_id, member_key, import_id, field_type, value) DO UPDATE SET
                        first_msg_ts_ms = MIN(first_msg_ts_ms, excluded.first_msg_ts_ms),
                        last_msg_ts_ms = MAX(last_msg_ts_ms, excluded.last_msg_ts_ms)
                    """,
                    [
                        (
                            group_id,
                            obs.member_key,
                            import_id,
                            obs.field_type.value,
                            obs.value,
                            obs.observed_at_ms,
                            obs.observed_time_source.value,
                            obs.observed_time_confidence.value,
                            obs.first_msg_ts_ms,
                            obs.last_msg_ts_ms,
                        )
                        for obs in observations
                    ],
                )

    def list_observed_names(self, group_id: GroupId, import_ids: Sequence[ImportId]) -> list[str]:
        """Normalized group cards and nicknames of these imports, past ones included."""
        if not import_ids:
            return []
        placeholders = ",".join("?" for _ in import_ids)
        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT DISTINCT value FROM member_observations
                WHERE group_id = ?
                  AND import_id IN ({placeholders})
                  AND field_type IN ('group_card', 'nickname')
                """,
                [group_id, *import_ids],
            ).fetchall()
        names = (normalize_for_search(str(row["value"])).strip().lstrip("@") for row in rows)
        return sorted({name for name in names if name})

    def list_members(self, group_id: GroupId) -> list[MemberProfile]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM members WHERE group_id = ? ORDER BY member_seq ASC",
                (group_id,),
            ).fetchall()
            return [_row_to_member(r) for r in rows]

    def get_member(self, group_id: GroupId, member_key: MemberKey) -> MemberProfile | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM members WHERE group_id = ? AND member_key = ?",
                (group_id, member_key),
            ).fetchone()
            return _row_to_member(row) if row is not None else None

    def update_member_governance(
        self,
        group_id: GroupId,
        member_key: MemberKey,
        *,
        custom_display_name: str | None = None,
        clear_custom_display_name: bool = False,
        hide_in_share: bool | None = None,
        is_bot_confirmed: bool | None = None,
    ) -> MemberProfile:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM members WHERE group_id = ? AND member_key = ?",
                (group_id, member_key),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Member not found: {member_key}")

            new_custom = (
                None
                if clear_custom_display_name
                else (
                    custom_display_name
                    if custom_display_name is not None
                    else row["custom_display_name"]
                )
            )
            new_hide = (
                int(hide_in_share) if hide_in_share is not None else int(row["hide_in_share"])
            )
            new_bot = (
                int(is_bot_confirmed)
                if is_bot_confirmed is not None
                else int(row["is_bot_confirmed"])
            )

            conn.execute(
                """
                UPDATE members
                SET custom_display_name = ?,
                    hide_in_share = ?,
                    is_bot_confirmed = ?
                WHERE group_id = ? AND member_key = ?
                """,
                (new_custom, new_hide, new_bot, group_id, member_key),
            )
            updated = conn.execute(
                "SELECT * FROM members WHERE group_id = ? AND member_key = ?",
                (group_id, member_key),
            ).fetchone()
            assert updated is not None
            # Persist privacy override independently so deleting source imports never un-hides
            known_names = sorted(
                {
                    str(v).strip()
                    for v in (
                        row["custom_display_name"],
                        new_custom,
                        updated["latest_group_card"],
                        updated["latest_nickname"],
                    )
                    if v and str(v).strip()
                }
            )
            known_accounts = sorted(
                {str(v).strip() for v in (updated["uid"], updated["uin"]) if v and str(v).strip()}
            )
            prev_ov = conn.execute(
                """
                SELECT known_names_json, known_accounts_json,
                       custom_name_overridden, hide_overridden
                FROM member_privacy_overrides
                WHERE group_id = ? AND member_key = ?
                """,
                (group_id, member_key),
            ).fetchone()
            custom_touched = clear_custom_display_name or custom_display_name is not None
            hide_touched = hide_in_share is not None
            custom_overridden = 1 if custom_touched else 0
            hide_overridden = 1 if hide_touched else 0
            if prev_ov is not None:
                if bool(prev_ov["custom_name_overridden"]):
                    custom_overridden = 1
                if bool(prev_ov["hide_overridden"]):
                    hide_overridden = 1
                for old_n in orjson.loads(str(prev_ov["known_names_json"] or "[]")):
                    if (
                        isinstance(old_n, str)
                        and old_n.strip()
                        and old_n.strip() not in known_names
                    ):
                        known_names.append(old_n.strip())
                for old_a in orjson.loads(str(prev_ov["known_accounts_json"] or "[]")):
                    if (
                        isinstance(old_a, str)
                        and old_a.strip()
                        and old_a.strip() not in known_accounts
                    ):
                        known_accounts.append(old_a.strip())
            conn.execute(
                """
                INSERT INTO member_privacy_overrides(
                    group_id, member_key, hide_in_share, hide_overridden,
                    custom_display_name, custom_name_overridden,
                    known_names_json, known_accounts_json, member_seq, updated_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_id, member_key) DO UPDATE SET
                    hide_in_share = excluded.hide_in_share,
                    hide_overridden = excluded.hide_overridden,
                    custom_display_name = excluded.custom_display_name,
                    custom_name_overridden = excluded.custom_name_overridden,
                    known_names_json = excluded.known_names_json,
                    known_accounts_json = excluded.known_accounts_json,
                    member_seq = excluded.member_seq,
                    updated_at_ms = excluded.updated_at_ms
                """,
                (
                    group_id,
                    member_key,
                    new_hide,
                    hide_overridden,
                    new_custom,
                    custom_overridden,
                    orjson.dumps(sorted(set(known_names))).decode("utf-8"),
                    orjson.dumps(sorted(set(known_accounts))).decode("utf-8"),
                    int(updated["member_seq"]),
                    int(time.time() * 1000),
                ),
            )
            return _row_to_member(updated)

    def list_privacy_overrides(self, group_id: GroupId) -> list[dict[str, Any]]:
        """Return persisted group-level privacy overrides (surviving source import deletion)."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM member_privacy_overrides WHERE group_id = ?",
                (group_id,),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                names = orjson.loads(str(r["known_names_json"] or "[]"))
                accounts = orjson.loads(str(r["known_accounts_json"] or "[]"))
                out.append(
                    {
                        "member_key": str(r["member_key"]),
                        "hide_in_share": bool(r["hide_in_share"]),
                        "hide_overridden": bool(r["hide_overridden"]),
                        "custom_display_name": (
                            str(r["custom_display_name"])
                            if r["custom_display_name"] is not None
                            else None
                        ),
                        "custom_name_overridden": bool(r["custom_name_overridden"]),
                        "known_names": [str(x) for x in names] if isinstance(names, list) else [],
                        "known_accounts": (
                            [str(x) for x in accounts] if isinstance(accounts, list) else []
                        ),
                        "member_seq": int(r["member_seq"]),
                    }
                )
            return out
