"""0005_backfill_search_index.py — Backfill search_variant_docs for pre-M1 databases."""

from __future__ import annotations

import sqlite3

from app.nlp.tokenizer import build_search_tokens, normalize_for_search
from app.storage.codec import decompress_message


def upgrade(conn: sqlite3.Connection) -> None:
    """Populate `search_variant_docs` (and FTS triggers) for existing message_variants."""
    cur = conn.execute(
        """
        SELECT mv.group_id, mv.msg_id, mv.variant_hash, mv.normalized_payload_zstd
        FROM message_variants mv
        WHERE mv.has_analyzable_text = 1
          AND NOT EXISTS (
              SELECT 1 FROM search_variant_docs d
              WHERE d.group_id = mv.group_id
                AND d.msg_id = mv.msg_id
                AND d.variant_hash = mv.variant_hash
          )
        """
    )
    while batch := cur.fetchmany(1000):
        rows: list[tuple[str, str, str, str, str, str]] = []
        for r in batch:
            msg = decompress_message(bytes(r["normalized_payload_zstd"]))
            if not msg.clean_text:
                continue
            norm = normalize_for_search(msg.clean_text)
            toks = build_search_tokens(norm)
            rows.append(
                (
                    str(r["group_id"]),
                    str(r["msg_id"]),
                    str(r["variant_hash"]),
                    msg.clean_text,
                    norm,
                    toks,
                )
            )
        if rows:
            conn.executemany(
                """
                INSERT OR IGNORE INTO search_variant_docs(
                    group_id, msg_id, variant_hash,
                    clean_text, clean_text_norm, tokens_text
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
