"""SQLite repository for group-scoped lexicon rules, undo history, and tokens-only FTS rebuild."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable
from typing import Any

import orjson

from app.domain.entities import LexiconHistoryEntry, LexiconRule
from app.domain.enums import LexiconAction, LexiconRuleType
from app.domain.ids import GroupId
from app.storage.db import SqliteDatabase


def _row_to_rule(row: sqlite3.Row) -> LexiconRule:
    target = orjson.loads(str(row["target_json"] or "{}"))
    parts_raw = target.get("parts") if isinstance(target, dict) else None
    parts = tuple(str(p) for p in parts_raw) if isinstance(parts_raw, list) else ()
    canon_raw = target.get("canonical") if isinstance(target, dict) else None
    canon = str(canon_raw) if isinstance(canon_raw, str) and canon_raw else None
    return LexiconRule(
        rule_id=str(row["rule_id"]),
        group_id=GroupId(str(row["group_id"])),
        rule_type=LexiconRuleType(str(row["rule_type"])),
        source_term=str(row["source_term"]),
        target_terms=parts,
        canonical_term=canon,
        active=bool(row["active"]),
        version_added=int(row["version_added"]),
        created_at_ms=int(row["created_at_ms"]),
    )


def _row_to_history(row: sqlite3.Row) -> LexiconHistoryEntry:
    return LexiconHistoryEntry(
        history_id=str(row["history_id"]),
        group_id=GroupId(str(row["group_id"])),
        action=LexiconAction(str(row["action"])),
        rule_id=str(row["rule_id"]),
        rule_type=LexiconRuleType(str(row["rule_type"])),
        source_term=str(row["source_term"]),
        lexicon_version=int(row["lexicon_version"]),
        created_at_ms=int(row["created_at_ms"]),
    )


def _rule_to_dict(rule: LexiconRule) -> dict[str, Any]:
    return {
        "rule_id": rule.rule_id,
        "group_id": str(rule.group_id),
        "rule_type": rule.rule_type.value,
        "source_term": rule.source_term,
        "target_json": _encode_target(rule.target_terms, rule.canonical_term),
        "active": int(rule.active),
        "version_added": rule.version_added,
        "created_at_ms": rule.created_at_ms,
    }


def _encode_target(target_terms: tuple[str, ...], canonical_term: str | None) -> str:
    payload: dict[str, Any] = {}
    if target_terms:
        payload["parts"] = list(target_terms)
    if canonical_term:
        payload["canonical"] = canonical_term
    return orjson.dumps(payload).decode("utf-8")


class SqliteLexiconRepository:
    """Persists group lexicon rules, multi-step undo history, and rebuilds FTS tokens only."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def list_rules(self, group_id: GroupId, *, active_only: bool = True) -> list[LexiconRule]:
        sql = (
            "SELECT * FROM lexicon_rules WHERE group_id = ? AND active = 1 "
            "ORDER BY created_at_ms DESC, rule_id ASC"
            if active_only
            else "SELECT * FROM lexicon_rules WHERE group_id = ? "
            "ORDER BY created_at_ms DESC, rule_id ASC"
        )
        with self._db.read_connection() as conn:
            rows = conn.execute(sql, (str(group_id),)).fetchall()
            return [_row_to_rule(r) for r in rows]

    def list_history(self, group_id: GroupId, *, limit: int = 50) -> list[LexiconHistoryEntry]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM lexicon_history
                WHERE group_id = ?
                ORDER BY created_at_ms DESC, history_id DESC
                LIMIT ?
                """,
                (str(group_id), limit),
            ).fetchall()
            return [_row_to_history(r) for r in rows]

    def add_rule(
        self,
        group_id: GroupId,
        rule_type: LexiconRuleType,
        source_term: str,
        *,
        target_terms: tuple[str, ...] = (),
        canonical_term: str | None = None,
        lexicon_version: int,
        now_ms: int,
    ) -> LexiconRule:
        target_json = _encode_target(target_terms, canonical_term)
        with self._db.transaction() as conn:
            existing = conn.execute(
                """
                SELECT * FROM lexicon_rules
                WHERE group_id = ? AND rule_type = ? AND source_term = ? AND active = 1
                LIMIT 1
                """,
                (str(group_id), rule_type.value, source_term),
            ).fetchone()

            before_json = (
                orjson.dumps(_rule_to_dict(_row_to_rule(existing))).decode("utf-8")
                if existing is not None
                else None
            )
            if existing is not None:
                rule_id = str(existing["rule_id"])
                conn.execute(
                    """
                    UPDATE lexicon_rules
                    SET target_json = ?, version_added = ?, created_at_ms = ?
                    WHERE rule_id = ?
                    """,
                    (target_json, lexicon_version, now_ms, rule_id),
                )
            else:
                rule_id = f"lex_{uuid.uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO lexicon_rules(
                        rule_id, group_id, rule_type, source_term,
                        target_json, active, version_added, created_at_ms
                    ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        rule_id,
                        str(group_id),
                        rule_type.value,
                        source_term,
                        target_json,
                        lexicon_version,
                        now_ms,
                    ),
                )

            row = conn.execute(
                "SELECT * FROM lexicon_rules WHERE rule_id = ?", (rule_id,)
            ).fetchone()
            assert row is not None
            saved = _row_to_rule(row)
            after_json = orjson.dumps(_rule_to_dict(saved)).decode("utf-8")

            hist_id = f"lxh_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO lexicon_history(
                    history_id, group_id, action, rule_id, rule_type, source_term,
                    before_json, after_json, undone, lexicon_version, created_at_ms
                ) VALUES (?, ?, 'add', ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    hist_id,
                    str(group_id),
                    rule_id,
                    rule_type.value,
                    source_term,
                    before_json,
                    after_json,
                    lexicon_version,
                    now_ms,
                ),
            )
            return saved

    def remove_rule(
        self,
        group_id: GroupId,
        rule_id: str,
        *,
        lexicon_version: int,
        now_ms: int,
    ) -> LexiconRule | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM lexicon_rules WHERE group_id = ? AND rule_id = ? AND active = 1",
                (str(group_id), rule_id),
            ).fetchone()
            if row is None:
                return None
            prev = _row_to_rule(row)
            before_json = orjson.dumps(_rule_to_dict(prev)).decode("utf-8")
            conn.execute(
                "UPDATE lexicon_rules SET active = 0 WHERE rule_id = ?",
                (rule_id,),
            )
            after_dict = _rule_to_dict(prev)
            after_dict["active"] = 0
            after_json = orjson.dumps(after_dict).decode("utf-8")
            hist_id = f"lxh_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO lexicon_history(
                    history_id, group_id, action, rule_id, rule_type, source_term,
                    before_json, after_json, undone, lexicon_version, created_at_ms
                ) VALUES (?, ?, 'remove', ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    hist_id,
                    str(group_id),
                    rule_id,
                    prev.rule_type.value,
                    prev.source_term,
                    before_json,
                    after_json,
                    lexicon_version,
                    now_ms,
                ),
            )
            return prev

    def undo_last(
        self,
        group_id: GroupId,
        *,
        lexicon_version: int,
        now_ms: int,
    ) -> LexiconHistoryEntry | None:
        with self._db.transaction() as conn:
            last = conn.execute(
                """
                SELECT * FROM lexicon_history
                WHERE group_id = ? AND action IN ('add', 'remove') AND undone = 0
                ORDER BY created_at_ms DESC, rowid DESC
                LIMIT 1
                """,
                (str(group_id),),
            ).fetchone()
            if last is None:
                return None

            rule_id = str(last["rule_id"])
            before_raw = last["before_json"]
            if before_raw is None:
                conn.execute("UPDATE lexicon_rules SET active = 0 WHERE rule_id = ?", (rule_id,))
            else:
                prev = orjson.loads(str(before_raw))
                conn.execute(
                    """
                    INSERT OR REPLACE INTO lexicon_rules(
                        rule_id, group_id, rule_type, source_term,
                        target_json, active, version_added, created_at_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(prev["rule_id"]),
                        str(prev["group_id"]),
                        str(prev["rule_type"]),
                        str(prev["source_term"]),
                        str(prev["target_json"]),
                        int(prev["active"]),
                        int(prev["version_added"]),
                        int(prev["created_at_ms"]),
                    ),
                )

            conn.execute(
                "UPDATE lexicon_history SET undone = 1 WHERE history_id = ?",
                (str(last["history_id"]),),
            )
            undo_id = f"lxh_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO lexicon_history(
                    history_id, group_id, action, rule_id, rule_type, source_term,
                    before_json, after_json, undone, lexicon_version, created_at_ms
                ) VALUES (?, ?, 'undo', ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    undo_id,
                    str(group_id),
                    rule_id,
                    str(last["rule_type"]),
                    str(last["source_term"]),
                    last["after_json"],
                    last["before_json"],
                    lexicon_version,
                    now_ms,
                ),
            )
            undo_row = conn.execute(
                "SELECT * FROM lexicon_history WHERE history_id = ?", (undo_id,)
            ).fetchone()
            assert undo_row is not None
            return _row_to_history(undo_row)

    def rebuild_group_fts_tokens(
        self,
        group_id: GroupId,
        tokenize_fn: Callable[[str], str],
        *,
        batch_size: int = 2000,
    ) -> int:
        """Rebuild ONLY `messages_fts_tokens` for `group_id` without touching trigram FTS.

        Migration 0006 splits UPDATE triggers so updating `tokens_text` ONLY fires
        `trg_search_variant_docs_au_tokens` when `tokens_text` actually changes.
        """
        updated = 0
        last_doc_id = 0
        with self._db.transaction() as conn:
            while True:
                rows = conn.execute(
                    """
                    SELECT doc_id, clean_text_norm, tokens_text
                    FROM search_variant_docs
                    WHERE group_id = ? AND doc_id > ?
                    ORDER BY doc_id ASC
                    LIMIT ?
                    """,
                    (str(group_id), last_doc_id, batch_size),
                ).fetchall()
                if not rows:
                    break

                updates: list[tuple[str, int]] = []
                for row in rows:
                    doc_id = int(row["doc_id"])
                    last_doc_id = doc_id
                    new_tokens = tokenize_fn(str(row["clean_text_norm"]))
                    if new_tokens != str(row["tokens_text"]):
                        updates.append((new_tokens, doc_id))

                if updates:
                    conn.executemany(
                        "UPDATE search_variant_docs SET tokens_text = ? WHERE doc_id = ?",
                        updates,
                    )
                    updated += len(updates)

        return updated
