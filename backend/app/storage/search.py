"""Per-Term three-tier Chinese & Emoji SQLite search engine and context window loader.

Invariants:
- Respects Dataset.import_ids and variant_hash selection strictly (zero leakage across imports).
- Uses Per-Term routing (L1 unicode61 tokens / L2 trigram / L3 exact instr / L1 union L3)
  with exact set intersection across terms.
- FTS5 candidate sets are materialized ONCE via CTEs (`AS MATERIALIZED`) so SQLite drives
  joins from FTS indexes in O(K log N) rather than scanning O(N^2).
- All FTS5 reserved operators are escaped as literal phrases; never throws FTS5 syntax errors.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.domain.entities import CanonicalMessage, Dataset
from app.domain.enums import InteractionScope
from app.domain.ids import MemberKey, MsgId
from app.nlp.tokenizer import PlannedTerm, plan_search_terms
from app.storage.codec import decompress_message
from app.storage.db import SqliteDatabase
from app.storage.search_sql import (
    append_element_clauses,
    append_scope_clause,
    build_dataset_edges_cte,
    build_matched_docs_cte,
    build_selected_cte,
)


@dataclass(frozen=True)
class SearchFilter:
    """Combined full-text + structured message search parameters."""

    query: str = ""
    member_keys: tuple[MemberKey, ...] = ()
    start_ts_ms: int | None = None
    end_ts_ms: int | None = None
    elem_types: tuple[str, ...] = ()
    has_image: bool | None = None
    has_reply: bool | None = None
    has_file: bool | None = None
    interaction_scope: InteractionScope = InteractionScope.ALL
    include_invalid: bool = False
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class SearchResult:
    """Paginated search result with transparent per-term routing plan."""

    total: int
    messages: list[CanonicalMessage]
    query_plan: list[PlannedTerm]
    elapsed_ms: float


@dataclass(frozen=True)
class ContextWindowResult:
    """Surrounding message context centered on a target msg_id inside a Dataset."""

    target_msg_id: MsgId
    target_index: int
    messages: list[CanonicalMessage]


@dataclass(frozen=True)
class MemoryHitRecord:
    """Lightweight chronological hit metadata for unbounded memory archaeology (zero Zstd)."""

    msg_id: MsgId
    ts_ms: int
    seq_num: int | None
    member_key: MemberKey
    source_order: int = 0


class SqliteSearchEngine:
    """Variant-aware three-tier search and context window retriever."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def search(
        self,
        dataset: Dataset,
        filters: SearchFilter,
        *,
        confirmed_bots: set[MemberKey] | None = None,
    ) -> SearchResult:
        """Execute Per-Term three-tier search scoped strictly to `dataset`."""
        t0 = time.perf_counter()
        planned = plan_search_terms(filters.query)
        if not dataset.import_ids:
            return SearchResult(total=0, messages=[], query_plan=planned, elapsed_ms=0.0)

        bots = confirmed_bots or set()
        cte_parts: list[str] = []
        cte_params: list[object] = []

        if planned:
            md_cte, md_params = build_matched_docs_cte(str(dataset.group_id), planned)
            cte_parts.append(md_cte)
            cte_params.extend(md_params)

        sel_cte, sel_params = build_selected_cte(dataset)
        cte_parts.append(sel_cte)
        cte_params.extend(sel_params)
        if filters.interaction_scope in (InteractionScope.BOT_HUMAN, InteractionScope.BOT_BOT):
            edges_cte, edges_params = build_dataset_edges_cte(dataset)
            cte_parts.append(edges_cte)
            cte_params.extend(edges_params)
        cte_sql = ",\n".join(cte_parts)

        from_sql = (
            """
            FROM matched_docs md
            JOIN selected_msgs s
              ON s.group_id = md.group_id
             AND s.msg_id = md.msg_id
             AND s.variant_hash = md.variant_hash
            """
            if planned
            else "FROM selected_msgs s"
        )

        where_clauses: list[str] = []
        where_params: list[object] = []

        eff_start = _max_opt(dataset.start_ts_ms, filters.start_ts_ms)
        eff_end = _min_opt(dataset.end_ts_ms, filters.end_ts_ms)
        if eff_start is not None:
            where_clauses.append("s.ts_ms >= ?")
            where_params.append(eff_start)
        if eff_end is not None:
            where_clauses.append("s.ts_ms <= ?")
            where_params.append(eff_end)
        if not filters.include_invalid:
            where_clauses.append("s.is_valid = 1")

        if filters.member_keys:
            ph = ",".join("?" for _ in filters.member_keys)
            where_clauses.append(f"s.member_key IN ({ph})")
            where_params.extend(str(m) for m in filters.member_keys)

        if not append_scope_clause(where_clauses, where_params, filters.interaction_scope, bots):
            elapsed = (time.perf_counter() - t0) * 1000.0
            return SearchResult(total=0, messages=[], query_plan=planned, elapsed_ms=elapsed)

        append_element_clauses(
            where_clauses,
            where_params,
            has_image=filters.has_image,
            has_reply=filters.has_reply,
            has_file=filters.has_file,
            elem_types=filters.elem_types,
        )

        where_sql = " AND ".join(where_clauses) if where_clauses else "1 = 1"

        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                WITH {cte_sql},
                filtered AS (
                    SELECT
                        s.group_id,
                        s.msg_id,
                        s.variant_hash,
                        s.ts_ms,
                        s.seq_num,
                        s.source_order
                    {from_sql}
                    WHERE {where_sql}
                ),
                paged AS (
                    SELECT
                        f.group_id,
                        f.msg_id,
                        f.variant_hash,
                        f.ts_ms,
                        f.seq_num,
                        f.source_order,
                        COUNT(*) OVER () AS total_cnt
                    FROM filtered f
                    ORDER BY
                        f.ts_ms ASC,
                        CASE WHEN f.seq_num IS NULL THEN 1 ELSE 0 END ASC,
                        f.seq_num ASC,
                        f.source_order ASC,
                        f.msg_id ASC
                    LIMIT ? OFFSET ?
                )
                SELECT p.total_cnt, mv.normalized_payload_zstd
                FROM paged p
                JOIN message_variants mv
                  ON mv.group_id = p.group_id
                 AND mv.msg_id = p.msg_id
                 AND mv.variant_hash = p.variant_hash
                ORDER BY
                    p.ts_ms ASC,
                    CASE WHEN p.seq_num IS NULL THEN 1 ELSE 0 END ASC,
                    p.seq_num ASC,
                    p.source_order ASC,
                    p.msg_id ASC
                """,
                [*cte_params, *where_params, filters.limit, filters.offset],
            ).fetchall()

            if rows:
                total = int(rows[0]["total_cnt"])
            elif filters.offset > 0 or filters.limit <= 0:
                count_row = conn.execute(
                    f"""
                    WITH {cte_sql}
                    SELECT COUNT(*) AS cnt
                    {from_sql}
                    WHERE {where_sql}
                    """,
                    [*cte_params, *where_params],
                ).fetchone()
                total = int(count_row["cnt"]) if count_row is not None else 0
            else:
                total = 0

        messages = [decompress_message(bytes(r["normalized_payload_zstd"])) for r in rows]
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return SearchResult(
            total=total,
            messages=messages,
            query_plan=planned,
            elapsed_ms=elapsed_ms,
        )

    def search_memory_hits(
        self,
        dataset: Dataset,
        filters: SearchFilter,
        *,
        confirmed_bots: set[MemberKey] | None = None,
    ) -> list[MemoryHitRecord]:
        """Return ALL chronological hit metadata for memory archaeology without Zstd overhead."""
        planned = plan_search_terms(filters.query)
        if not dataset.import_ids:
            return []

        bots = confirmed_bots or set()
        cte_parts: list[str] = []
        cte_params: list[object] = []

        if planned:
            md_cte, md_params = build_matched_docs_cte(str(dataset.group_id), planned)
            cte_parts.append(md_cte)
            cte_params.extend(md_params)

        sel_cte, sel_params = build_selected_cte(dataset)
        cte_parts.append(sel_cte)
        cte_params.extend(sel_params)
        if filters.interaction_scope in (InteractionScope.BOT_HUMAN, InteractionScope.BOT_BOT):
            edges_cte, edges_params = build_dataset_edges_cte(dataset)
            cte_parts.append(edges_cte)
            cte_params.extend(edges_params)
        cte_sql = ",\n".join(cte_parts)

        from_sql = (
            """
            FROM matched_docs md
            JOIN selected_msgs s
              ON s.group_id = md.group_id
             AND s.msg_id = md.msg_id
             AND s.variant_hash = md.variant_hash
            """
            if planned
            else "FROM selected_msgs s"
        )

        where_clauses: list[str] = []
        where_params: list[object] = []

        eff_start = _max_opt(dataset.start_ts_ms, filters.start_ts_ms)
        eff_end = _min_opt(dataset.end_ts_ms, filters.end_ts_ms)
        if eff_start is not None:
            where_clauses.append("s.ts_ms >= ?")
            where_params.append(eff_start)
        if eff_end is not None:
            where_clauses.append("s.ts_ms <= ?")
            where_params.append(eff_end)
        if not filters.include_invalid:
            where_clauses.append("s.is_valid = 1")

        if not append_scope_clause(where_clauses, where_params, filters.interaction_scope, bots):
            return []

        where_sql = " AND ".join(where_clauses) if where_clauses else "1 = 1"
        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                WITH {cte_sql}
                SELECT s.msg_id, s.ts_ms, s.seq_num, s.member_key, s.source_order
                {from_sql}
                WHERE {where_sql}
                ORDER BY
                    s.ts_ms ASC,
                    CASE WHEN s.seq_num IS NULL THEN 1 ELSE 0 END ASC,
                    s.seq_num ASC,
                    s.source_order ASC,
                    s.msg_id ASC
                """,
                [*cte_params, *where_params],
            ).fetchall()

        return [
            MemoryHitRecord(
                msg_id=MsgId(str(r["msg_id"])),
                ts_ms=int(r["ts_ms"]),
                seq_num=int(r["seq_num"]) if r["seq_num"] is not None else None,
                member_key=MemberKey(str(r["member_key"])),
                source_order=int(r["source_order"]),
            )
            for r in rows
        ]

    def get_message_context(
        self,
        dataset: Dataset,
        msg_id: MsgId,
        *,
        before: int = 10,
        after: int = 10,
    ) -> ContextWindowResult | None:
        """Fetch deterministic surrounding messages around `msg_id` within `dataset`."""
        if not dataset.import_ids:
            return None

        cte_sql, cte_params = build_selected_cte(dataset, include_payload=True)
        win_clauses: list[str] = []
        win_params: list[object] = []
        if dataset.start_ts_ms is not None:
            win_clauses.append("s.ts_ms >= ?")
            win_params.append(dataset.start_ts_ms)
        if dataset.end_ts_ms is not None:
            win_clauses.append("s.ts_ms <= ?")
            win_params.append(dataset.end_ts_ms)
        win_sql = (" AND " + " AND ".join(win_clauses)) if win_clauses else ""

        with self._db.read_connection() as conn:
            anchor = conn.execute(
                f"""
                WITH {cte_sql}
                SELECT
                    s.msg_id,
                    s.ts_ms,
                    CASE WHEN s.seq_num IS NULL THEN 1 ELSE 0 END AS seq_null,
                    COALESCE(s.seq_num, 0) AS seq_val,
                    s.source_order,
                    s.normalized_payload_zstd
                FROM selected_msgs s
                WHERE s.msg_id = ?{win_sql}
                LIMIT 1
                """,
                [*cte_params, str(msg_id), *win_params],
            ).fetchone()
            if anchor is None:
                return None

            key = (
                int(anchor["ts_ms"]),
                int(anchor["seq_null"]),
                int(anchor["seq_val"]),
                int(anchor["source_order"]),
                str(anchor["msg_id"]),
            )
            sort_tuple_sql = (
                "(s.ts_ms, CASE WHEN s.seq_num IS NULL THEN 1 ELSE 0 END, "
                "COALESCE(s.seq_num, 0), s.source_order, s.msg_id)"
            )

            prev_rows = conn.execute(
                f"""
                WITH {cte_sql}
                SELECT s.normalized_payload_zstd
                FROM selected_msgs s
                WHERE {sort_tuple_sql} < (?, ?, ?, ?, ?){win_sql}
                ORDER BY
                    s.ts_ms DESC,
                    CASE WHEN s.seq_num IS NULL THEN 1 ELSE 0 END DESC,
                    COALESCE(s.seq_num, 0) DESC,
                    s.source_order DESC,
                    s.msg_id DESC
                LIMIT ?
                """,
                [*cte_params, *key, *win_params, max(0, before)],
            ).fetchall()

            next_rows = conn.execute(
                f"""
                WITH {cte_sql}
                SELECT s.normalized_payload_zstd
                FROM selected_msgs s
                WHERE {sort_tuple_sql} > (?, ?, ?, ?, ?){win_sql}
                ORDER BY
                    s.ts_ms ASC,
                    CASE WHEN s.seq_num IS NULL THEN 1 ELSE 0 END ASC,
                    COALESCE(s.seq_num, 0) ASC,
                    s.source_order ASC,
                    s.msg_id ASC
                LIMIT ?
                """,
                [*cte_params, *key, *win_params, max(0, after)],
            ).fetchall()

        prev_msgs = [
            decompress_message(bytes(r["normalized_payload_zstd"])) for r in reversed(prev_rows)
        ]
        anchor_msg = decompress_message(bytes(anchor["normalized_payload_zstd"]))
        next_msgs = [decompress_message(bytes(r["normalized_payload_zstd"])) for r in next_rows]
        combined = [*prev_msgs, anchor_msg, *next_msgs]
        return ContextWindowResult(
            target_msg_id=msg_id,
            target_index=len(prev_msgs),
            messages=combined,
        )


def _max_opt(a: int | None, b: int | None) -> int | None:
    if a is None:
        return b
    if b is None:
        return a
    return max(a, b)


def _min_opt(a: int | None, b: int | None) -> int | None:
    if a is None:
        return b
    if b is None:
        return a
    return min(a, b)
