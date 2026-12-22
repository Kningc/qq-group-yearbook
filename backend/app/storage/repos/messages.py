"""Streaming O(1)-RAM SQLite repository for messages, variants, sources, elements, interactions."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

import orjson

from app.domain.entities import CanonicalMessage, ParsedRecord
from app.domain.ids import GroupId, ImportId
from app.nlp.lexicon_rules import CompiledLexicon
from app.nlp.tokenizer import build_search_tokens, normalize_for_search
from app.storage.codec import compress_message, decompress_message
from app.storage.db import SqliteDatabase
from app.storage.repos.groups import PRIORITY_ORDER_SQL
from app.storage.repos.interaction_edges import materialize_import_interactions


class SqliteMessageRepository:
    """Batch persistence using executemany and per-message priority reconciliation (O(1) RAM)."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def persist_import_batch(
        self,
        group_id: GroupId,
        import_id: ImportId,
        records: Sequence[ParsedRecord],
        *,
        import_priority_key: tuple[int, int, int],
        has_prior_committed_messages: bool = True,
        compiled_lexicon: CompiledLexicon | None = None,
    ) -> tuple[int, int]:
        """Persist a batch of ParsedRecords comparing priority strictly per message.

        Returns `(duplicate_count, conflict_count)` within this batch.
        """
        if not records:
            return 0, 0

        duplicate_count = 0
        conflict_count = 0

        with self._db.transaction() as conn:
            msg_ids = [str(r.message.msg_id) for r in records]
            existing_map = (
                self._fetch_existing_active_priorities(conn, group_id, msg_ids)
                if has_prior_committed_messages
                else {}
            )
            seen_in_import = self._fetch_existing_import_msg_ids(conn, group_id, import_id, msg_ids)

            variant_rows: list[tuple[object, ...]] = []
            search_doc_rows: list[tuple[object, ...]] = []
            elem_rows: list[tuple[object, ...]] = []
            at_rows: list[tuple[object, ...]] = []
            source_rows: list[tuple[object, ...]] = []
            insert_msg_rows: list[tuple[object, ...]] = []
            update_msg_rows: list[tuple[object, ...]] = []

            for rec in records:
                msg = rec.message
                mid = str(msg.msg_id)

                if mid in seen_in_import:
                    duplicate_count += 1
                    continue
                seen_in_import.add(mid)

                existing_entry = existing_map.get(mid)
                prev_hash = existing_entry[0] if existing_entry is not None else None
                prev_priority = existing_entry[1] if existing_entry is not None else None
                has_conflict = prev_hash is not None and prev_hash != str(msg.variant_hash)
                if has_conflict:
                    conflict_count += 1

                variant_rows.append(
                    (
                        group_id,
                        mid,
                        msg.variant_hash,
                        compress_message(msg),
                        int(msg.is_recalled),
                        int(msg.is_system),
                        int(msg.is_valid),
                        int(msg.has_text_elem),
                        int(msg.has_markdown_elem),
                        int(msg.has_analyzable_text),
                        msg.reply_to_msg_id,
                        import_id,
                        msg.member_key,
                        msg.ts_ms,
                        msg.seq_num,
                    )
                )

                if msg.clean_text:
                    norm_text = normalize_for_search(msg.clean_text)
                    search_doc_rows.append(
                        (
                            group_id,
                            mid,
                            msg.variant_hash,
                            msg.clean_text,
                            norm_text,
                            build_search_tokens(norm_text, compiled_lexicon),
                        )
                    )

                for elem in msg.elements:
                    elem_rows.append(
                        (
                            group_id,
                            mid,
                            msg.variant_hash,
                            elem.elem_index,
                            elem.elem_type.value,
                            elem.md5,
                            elem.sub_type,
                            elem.size,
                            elem.duration,
                            elem.target_uid,
                            elem.referenced_msg_id,
                            elem.face_id,
                            elem.emoji_id,
                            elem.bot_appid,
                            orjson.dumps(elem.extra_json).decode("utf-8"),
                        )
                    )

                for at_key in msg.at_member_keys:
                    at_rows.append((group_id, mid, msg.variant_hash, at_key))

                conflict_detail = (
                    orjson.dumps({"previous_active_variant_hash": prev_hash}).decode("utf-8")
                    if has_conflict
                    else "{}"
                )
                source_rows.append(
                    (
                        group_id,
                        mid,
                        import_id,
                        msg.variant_hash,
                        rec.chunk_index,
                        rec.line_no,
                        rec.source_order,
                        int(has_conflict),
                        conflict_detail,
                    )
                )

                if prev_hash is None:
                    insert_msg_rows.append(
                        (
                            group_id,
                            mid,
                            msg.variant_hash,
                            msg.seq_raw,
                            msg.seq_num,
                            rec.source_order,
                            msg.ts_ms,
                            msg.member_key,
                            msg.raw_type,
                            int(msg.is_system),
                            int(msg.is_recalled),
                            int(msg.is_valid),
                            int(msg.has_text_elem),
                            int(msg.has_markdown_elem),
                            int(msg.has_analyzable_text),
                            msg.clean_text,
                            msg.char_count,
                            msg.reply_to_msg_id,
                        )
                    )
                    existing_map[mid] = (str(msg.variant_hash), import_priority_key)
                elif has_conflict and (
                    prev_priority is None or import_priority_key >= prev_priority
                ):
                    update_msg_rows.append(
                        (
                            msg.variant_hash,
                            msg.seq_raw,
                            msg.seq_num,
                            rec.source_order,
                            msg.ts_ms,
                            msg.member_key,
                            msg.raw_type,
                            int(msg.is_system),
                            int(msg.is_recalled),
                            int(msg.is_valid),
                            int(msg.has_text_elem),
                            int(msg.has_markdown_elem),
                            int(msg.has_analyzable_text),
                            msg.clean_text,
                            msg.char_count,
                            msg.reply_to_msg_id,
                            group_id,
                            mid,
                        )
                    )
                    existing_map[mid] = (str(msg.variant_hash), import_priority_key)

            conn.executemany(
                """
                INSERT OR IGNORE INTO message_variants(
                    group_id, msg_id, variant_hash, normalized_payload_zstd,
                    is_recalled, is_system, is_valid,
                    has_text_elem, has_markdown_elem, has_analyzable_text,
                    reply_to_msg_id, first_import_id, member_key, ts_ms, seq_num
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                variant_rows,
            )
            if search_doc_rows:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO search_variant_docs(
                        group_id, msg_id, variant_hash,
                        clean_text, clean_text_norm, tokens_text
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    search_doc_rows,
                )
            if elem_rows:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO message_elements(
                        group_id, msg_id, variant_hash, elem_index, elem_type,
                        md5, sub_type, size, duration,
                        target_uid, referenced_msg_id, face_id, emoji_id, bot_appid,
                        payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    elem_rows,
                )
            if at_rows:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO message_at_targets(
                        group_id, msg_id, variant_hash, target_member_key
                    ) VALUES (?, ?, ?, ?)
                    """,
                    at_rows,
                )
            conn.executemany(
                """
                INSERT OR IGNORE INTO message_sources(
                    group_id, msg_id, import_id, variant_hash,
                    chunk_index, line_no, source_order,
                    conflict_flag, conflict_detail_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                source_rows,
            )
            if insert_msg_rows:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO messages(
                        group_id, msg_id, active_variant_hash,
                        seq_raw, seq_num, source_order, ts_ms, member_key,
                        raw_type, is_system, is_recalled, is_valid,
                        has_text_elem, has_markdown_elem, has_analyzable_text,
                        clean_text, char_count, reply_to_msg_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    insert_msg_rows,
                )
            if update_msg_rows:
                conn.executemany(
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
                    update_msg_rows,
                )

        return duplicate_count, conflict_count

    def list_member_variants(
        self, group_id: GroupId, member_key: str
    ) -> list[tuple[CanonicalMessage, frozenset[str]]]:
        """Every stored variant a member authored, with the committed imports that carry it."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT mv.normalized_payload_zstd AS payload,
                       GROUP_CONCAT(ms.import_id) AS import_ids
                FROM message_variants mv
                JOIN message_sources ms
                  ON ms.group_id = mv.group_id AND ms.msg_id = mv.msg_id
                 AND ms.variant_hash = mv.variant_hash
                JOIN imports i ON i.import_id = ms.import_id
                WHERE mv.group_id = ? AND mv.member_key = ? AND i.status = 'committed'
                GROUP BY mv.msg_id, mv.variant_hash
                """,
                (group_id, member_key),
            ).fetchall()
        return [
            (decompress_message(bytes(r["payload"])), frozenset(str(r["import_ids"]).split(",")))
            for r in rows
        ]

    def materialize_interactions_for_import(
        self,
        group_id: GroupId,
        import_id: ImportId,
    ) -> int:
        """Build deduplicated `(group_id, msg_id, variant_hash, to_member)` edges purely in SQL.

        Uses zero blob decompression and O(1) Python memory even for 1,000,000+ messages.
        """
        with self._db.transaction() as conn:
            return materialize_import_interactions(conn, str(group_id), str(import_id))

    @staticmethod
    def _fetch_existing_active_priorities(
        conn: sqlite3.Connection,
        group_id: GroupId,
        msg_ids: list[str],
    ) -> dict[str, tuple[str, tuple[int, int, int]]]:
        """Return `{msg_id: (active_variant_hash, best_committed_priority_key)}` per message."""
        result: dict[str, tuple[str, tuple[int, int, int]]] = {}
        chunk_size = 500
        for i in range(0, len(msg_ids), chunk_size):
            batch = msg_ids[i : i + chunk_size]
            placeholders = ",".join("?" for _ in batch)
            rows = conn.execute(
                f"""
                WITH ranked AS (
                    SELECT
                        ms.msg_id,
                        CASE WHEN i.export_time_confidence = 'high' THEN 1 ELSE 0 END AS is_high,
                        CASE
                            WHEN i.export_time_confidence = 'high'
                            THEN COALESCE(i.export_time_ms, -1)
                            ELSE -1
                        END AS high_ts,
                        i.imported_at_ms,
                        ROW_NUMBER() OVER (
                            PARTITION BY ms.msg_id
                            ORDER BY {PRIORITY_ORDER_SQL}
                        ) AS rn
                    FROM message_sources ms
                    JOIN imports i ON i.import_id = ms.import_id
                    WHERE ms.group_id = ?
                      AND ms.msg_id IN ({placeholders})
                      AND i.status = 'committed'
                )
                SELECT
                    m.msg_id,
                    m.active_variant_hash,
                    COALESCE(r.is_high, 0) AS is_high,
                    COALESCE(r.high_ts, -1) AS high_ts,
                    COALESCE(r.imported_at_ms, -1) AS imported_at_ms
                FROM messages m
                LEFT JOIN ranked r ON r.msg_id = m.msg_id AND r.rn = 1
                WHERE m.group_id = ? AND m.msg_id IN ({placeholders})
                """,
                [group_id, *batch, group_id, *batch],
            ).fetchall()
            for r in rows:
                prio = (int(r["is_high"]), int(r["high_ts"]), int(r["imported_at_ms"]))
                result[str(r["msg_id"])] = (str(r["active_variant_hash"]), prio)
        return result

    @staticmethod
    def _fetch_existing_import_msg_ids(
        conn: sqlite3.Connection,
        group_id: GroupId,
        import_id: ImportId,
        msg_ids: list[str],
    ) -> set[str]:
        result: set[str] = set()
        chunk_size = 500
        for i in range(0, len(msg_ids), chunk_size):
            batch = msg_ids[i : i + chunk_size]
            placeholders = ",".join("?" for _ in batch)
            rows = conn.execute(
                f"""
                SELECT msg_id
                FROM message_sources
                WHERE group_id = ? AND import_id = ? AND msg_id IN ({placeholders})
                """,
                [group_id, import_id, *batch],
            ).fetchall()
            for r in rows:
                result.add(str(r["msg_id"]))
        return result
