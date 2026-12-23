"""Variant-aware, O(1)-RAM streaming read-only DatasetView implementation."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import orjson

from app.domain.entities import (
    CanonicalMessage,
    Dataset,
    ImportCounts,
    InteractionEdge,
    MemberProfile,
)
from app.domain.enums import InteractionScope
from app.domain.ids import MemberKey, MsgId
from app.storage.codec import decompress_message
from app.storage.db import SqliteDatabase
from app.storage.repos.dataset_interactions import iter_dataset_interactions
from app.storage.repos.members import SqliteMemberRepository
from app.storage.repos.reconcile import PRIORITY_ORDER_SQL


class SqliteDatasetView:
    """Variant-aware, O(1)-RAM streaming read-only view scoped strictly to Dataset.import_ids."""

    def __init__(
        self,
        db: SqliteDatabase,
        member_repo: SqliteMemberRepository,
        dataset: Dataset,
    ) -> None:
        self._db = db
        self._member_repo = member_repo
        self._dataset = dataset

    @property
    def dataset(self) -> Dataset:
        return self._dataset

    def _selected_cte(self, *, include_payload: bool = False) -> tuple[str, list[object]]:
        """Return CTE `selected_msgs` selecting winning committed variant per msg_id."""
        payload_col = (
            ",\n                        mv.normalized_payload_zstd" if include_payload else ""
        )
        if len(self._dataset.import_ids) == 1:
            cte = f"""
                selected_msgs AS (
                    SELECT
                        ms.group_id,
                        ms.msg_id,
                        ms.variant_hash,
                        ms.source_order,
                        mv.member_key,
                        mv.ts_ms,
                        mv.seq_num,
                        mv.is_valid,
                        mv.has_text_elem,
                        mv.has_markdown_elem,
                        mv.has_analyzable_text,
                        mv.reply_to_msg_id{payload_col}
                    FROM message_sources ms
                    JOIN imports i ON i.import_id = ms.import_id
                    JOIN message_variants mv
                      ON mv.group_id = ms.group_id
                     AND mv.msg_id = ms.msg_id
                     AND mv.variant_hash = ms.variant_hash
                    WHERE ms.group_id = ?
                      AND ms.import_id = ?
                      AND i.status = 'committed'
                )
            """
            return cte, [self._dataset.group_id, self._dataset.import_ids[0]]

        placeholders = ",".join("?" for _ in self._dataset.import_ids)
        cte = f"""
            ranked_sources AS (
                SELECT
                    ms.group_id,
                    ms.msg_id,
                    ms.variant_hash,
                    ms.source_order,
                    ROW_NUMBER() OVER (
                        PARTITION BY ms.group_id, ms.msg_id
                        ORDER BY {PRIORITY_ORDER_SQL}
                    ) AS rn
                FROM message_sources ms
                JOIN imports i ON i.import_id = ms.import_id
                WHERE ms.group_id = ?
                  AND ms.import_id IN ({placeholders})
                  AND i.status = 'committed'
            ),
            selected_msgs AS (
                SELECT
                    r.group_id,
                    r.msg_id,
                    r.variant_hash,
                    r.source_order,
                    mv.member_key,
                    mv.ts_ms,
                    mv.seq_num,
                    mv.is_valid,
                    mv.has_text_elem,
                    mv.has_markdown_elem,
                    mv.has_analyzable_text,
                    mv.reply_to_msg_id{payload_col}
                FROM ranked_sources r
                JOIN message_variants mv
                  ON mv.group_id = r.group_id
                 AND mv.msg_id = r.msg_id
                 AND mv.variant_hash = r.variant_hash
                WHERE r.rn = 1
            )
        """
        return cte, [self._dataset.group_id, *self._dataset.import_ids]

    def _window_clause(self, alias: str = "s") -> tuple[str, list[object]]:
        clauses: list[str] = []
        params: list[object] = []
        if self._dataset.start_ts_ms is not None:
            clauses.append(f"{alias}.ts_ms >= ?")
            params.append(self._dataset.start_ts_ms)
        if self._dataset.end_ts_ms is not None:
            clauses.append(f"{alias}.ts_ms <= ?")
            params.append(self._dataset.end_ts_ms)
        return (" AND ".join(clauses) if clauses else "1 = 1"), params

    def iter_messages(self, member_keys: Sequence[MemberKey] = ()) -> Iterator[CanonicalMessage]:
        """Stream canonical messages in deterministic order using bounded cursor fetches.

        Decoding is the expensive part, so messages of other members are skipped before it.
        """
        if not self._dataset.import_ids:
            return
        cte, cte_params = self._selected_cte(include_payload=True)
        win_sql, win_params = self._window_clause("s")
        if member_keys:
            win_sql += f" AND s.member_key IN ({','.join('?' for _ in member_keys)})"
            win_params = [*win_params, *member_keys]

        with self._db.read_connection() as conn:
            cur = conn.execute(
                f"""
                WITH {cte}
                SELECT s.normalized_payload_zstd
                FROM selected_msgs s
                WHERE {win_sql}
                ORDER BY
                    s.ts_ms ASC,
                    CASE WHEN s.seq_num IS NULL THEN 1 ELSE 0 END ASC,
                    s.seq_num ASC,
                    s.source_order ASC,
                    s.msg_id ASC
                """,
                [*cte_params, *win_params],
            )
            while batch := cur.fetchmany(1000):
                for row in batch:
                    yield decompress_message(bytes(row["normalized_payload_zstd"]))

    def get_message(self, msg_id: MsgId) -> CanonicalMessage | None:
        if not self._dataset.import_ids:
            return None
        placeholders = ",".join("?" for _ in self._dataset.import_ids)
        with self._db.read_connection() as conn:
            row = conn.execute(
                f"""
                SELECT mv.normalized_payload_zstd
                FROM message_sources ms
                JOIN imports i ON i.import_id = ms.import_id
                JOIN message_variants mv
                  ON mv.group_id = ms.group_id
                 AND mv.msg_id = ms.msg_id
                 AND mv.variant_hash = ms.variant_hash
                WHERE ms.group_id = ?
                  AND ms.msg_id = ?
                  AND ms.import_id IN ({placeholders})
                  AND i.status = 'committed'
                ORDER BY {PRIORITY_ORDER_SQL}
                LIMIT 1
                """,
                [self._dataset.group_id, msg_id, *self._dataset.import_ids],
            ).fetchone()
            if row is None:
                return None
            return decompress_message(bytes(row["normalized_payload_zstd"]))

    def get_counts(self) -> ImportCounts:
        """Compute exact six-layer counting funnel purely in SQL (O(1) RAM)."""
        if not self._dataset.import_ids:
            return ImportCounts()

        placeholders = ",".join("?" for _ in self._dataset.import_ids)
        cte, cte_params = self._selected_cte()
        win_sql, win_params = self._window_clause("s")

        with self._db.read_connection() as conn:
            imp_row = conn.execute(
                f"""
                SELECT
                    COALESCE(SUM(input_record_count), 0) AS total_input,
                    COALESCE(SUM(parsed_record_count), 0) AS total_parsed
                FROM imports
                WHERE group_id = ?
                  AND import_id IN ({placeholders})
                  AND status = 'committed'
                """,
                [self._dataset.group_id, *self._dataset.import_ids],
            ).fetchone()

            agg_row = conn.execute(
                f"""
                WITH {cte}
                SELECT
                    COUNT(*) AS unique_cnt,
                    COALESCE(SUM(CASE WHEN s.is_valid = 1 THEN 1 ELSE 0 END), 0) AS valid_cnt,
                    COALESCE(
                        SUM(CASE WHEN s.is_valid = 1 AND s.has_text_elem = 1 THEN 1 ELSE 0 END),
                        0
                    ) AS text_cnt,
                    COALESCE(
                        SUM(CASE WHEN s.is_valid = 1 AND s.has_markdown_elem = 1 THEN 1 ELSE 0 END),
                        0
                    ) AS md_cnt,
                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.is_valid = 1 AND s.has_analyzable_text = 1 THEN 1
                                ELSE 0
                            END
                        ),
                        0
                    ) AS analyzable_cnt
                FROM selected_msgs s
                WHERE {win_sql}
                """,
                [*cte_params, *win_params],
            ).fetchone()

        total_input = int(imp_row["total_input"]) if imp_row is not None else 0
        total_parsed = int(imp_row["total_parsed"]) if imp_row is not None else 0
        malformed = max(0, total_input - total_parsed)

        unique_count = int(agg_row["unique_cnt"]) if agg_row is not None else 0
        has_window = self._dataset.start_ts_ms is not None or self._dataset.end_ts_ms is not None
        if has_window:
            # Source records of messages whose effective variant is in the window; records the
            # window leaves out are not duplicates.
            src_sql, src_params = self._window_clause("src")
            with self._db.read_connection() as conn:
                w_row = conn.execute(
                    f"""
                    SELECT COUNT(*) AS w_parsed FROM (
                        SELECT FIRST_VALUE(mv.ts_ms) OVER (
                            PARTITION BY ms.msg_id ORDER BY {PRIORITY_ORDER_SQL}
                        ) AS ts_ms
                        FROM message_sources ms
                        JOIN imports i ON i.import_id = ms.import_id
                        JOIN message_variants mv
                          ON mv.group_id = ms.group_id
                         AND mv.msg_id = ms.msg_id
                         AND mv.variant_hash = ms.variant_hash
                        WHERE ms.group_id = ?
                          AND ms.import_id IN ({placeholders})
                          AND i.status = 'committed'
                    ) src
                    WHERE {src_sql}
                    """,
                    [self._dataset.group_id, *self._dataset.import_ids, *src_params],
                ).fetchone()
            total_parsed = int(w_row["w_parsed"]) if w_row is not None else unique_count
            total_input = total_parsed
            malformed = 0
            duplicate_count = max(0, total_parsed - unique_count)
        else:
            duplicate_count = max(0, total_parsed - unique_count)

        return ImportCounts(
            input_record_count=total_input,
            parsed_record_count=total_parsed,
            malformed_record_count=malformed,
            duplicate_record_count=duplicate_count,
            unique_message_count=unique_count,
            valid_message_count=int(agg_row["valid_cnt"]) if agg_row is not None else 0,
            text_elem_message_count=int(agg_row["text_cnt"]) if agg_row is not None else 0,
            markdown_elem_message_count=int(agg_row["md_cnt"]) if agg_row is not None else 0,
            analyzable_text_message_count=(
                int(agg_row["analyzable_cnt"]) if agg_row is not None else 0
            ),
        )

    def count_same_second_seq_inversions(
        self,
        *,
        member_keys: tuple[MemberKey, ...] = (),
        elem_types: tuple[str, ...] = (),
    ) -> int:
        """Count same-second sequence inversions in source order within the active filter."""
        if not self._dataset.import_ids:
            return 0
        cte, cte_params = self._selected_cte()
        win_sql, win_params = self._window_clause("s")
        extra_clauses: list[str] = [win_sql]
        extra_params: list[object] = list(win_params)

        if member_keys:
            ph = ",".join("?" for _ in member_keys)
            extra_clauses.append(f"s.member_key IN ({ph})")
            extra_params.extend(str(m) for m in member_keys)

        if elem_types:
            sub: list[str] = []
            for et in elem_types:
                if et in {"photo", "sticker"}:
                    sub.append("(me.elem_type = 'image' AND me.sub_type = ?)")
                    extra_params.append(et)
                else:
                    sub.append("me.elem_type = ?")
                    extra_params.append(et)
            extra_clauses.append(
                f"EXISTS (SELECT 1 FROM message_elements me "
                f"WHERE me.group_id = s.group_id AND me.msg_id = s.msg_id "
                f"AND me.variant_hash = s.variant_hash AND ({' OR '.join(sub)}))"
            )

        filter_sql = " AND ".join(extra_clauses)
        with self._db.read_connection() as conn:
            row = conn.execute(
                f"""
                WITH {cte},
                ordered AS (
                    SELECT
                        CAST(s.ts_ms / 1000 AS INTEGER) AS sec,
                        s.seq_num,
                        LAG(CAST(s.ts_ms / 1000 AS INTEGER)) OVER (
                            ORDER BY s.source_order ASC, s.msg_id ASC
                        ) AS prev_sec,
                        LAG(s.seq_num) OVER (
                            ORDER BY s.source_order ASC, s.msg_id ASC
                        ) AS prev_seq
                    FROM selected_msgs s
                    WHERE {filter_sql}
                )
                SELECT COUNT(*) AS inv_cnt
                FROM ordered
                WHERE prev_sec IS NOT NULL
                  AND sec = prev_sec
                  AND seq_num IS NOT NULL
                  AND prev_seq IS NOT NULL
                  AND seq_num < prev_seq
                """,
                [*cte_params, *extra_params],
            ).fetchone()
        return int(row["inv_cnt"]) if row is not None else 0

    def list_member_names(self) -> list[str]:
        """Names from these imports alone, so a dataset's statistics depend on nothing else."""
        return SqliteMemberRepository(self._db).list_observed_names(
            self._dataset.group_id, self._dataset.import_ids
        )

    def list_members(self) -> list[MemberProfile]:
        """Return members strictly scoped to this Dataset's imports with isolated observations."""
        if not self._dataset.import_ids:
            return []

        placeholders = ",".join("?" for _ in self._dataset.import_ids)
        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    p.member_key,
                    p.uid,
                    p.uin,
                    p.latest_group_card,
                    p.latest_nickname,
                    p.latest_title,
                    p.is_bot_candidate,
                    p.bot_signals_json,
                    m.custom_display_name,
                    m.is_bot_confirmed,
                    m.hide_in_share,
                    m.member_seq,
                    p.first_msg_ts_ms
                FROM member_import_profiles p
                JOIN imports i ON i.import_id = p.import_id
                JOIN members m
                  ON m.group_id = p.group_id
                 AND m.member_key = p.member_key
                WHERE p.group_id = ?
                  AND p.import_id IN ({placeholders})
                  AND i.status = 'committed'
                ORDER BY {PRIORITY_ORDER_SQL}
                """,
                [self._dataset.group_id, *self._dataset.import_ids],
            ).fetchall()

        grouped: dict[str, dict[str, object]] = {}
        signals_by_mk: dict[str, set[str]] = {}
        first_seen: dict[str, int] = {}
        for r in rows:
            mk = str(r["member_key"])
            sig_set = signals_by_mk.setdefault(mk, set())
            raw_sig = orjson.loads(str(r["bot_signals_json"] or "[]"))
            if isinstance(raw_sig, list):
                sig_set.update(str(s) for s in raw_sig)

            first_ts = int(r["first_msg_ts_ms"])
            first_seen[mk] = min(first_seen.get(mk, first_ts), first_ts)
            existing = grouped.get(mk)
            if existing is None:
                grouped[mk] = {
                    "uid": r["uid"],
                    "uin": r["uin"],
                    "latest_group_card": r["latest_group_card"],
                    "latest_nickname": r["latest_nickname"],
                    "latest_title": r["latest_title"],
                    "is_bot_candidate": bool(r["is_bot_candidate"]),
                    "custom_display_name": r["custom_display_name"],
                    "is_bot_confirmed": bool(r["is_bot_confirmed"]),
                    "hide_in_share": bool(r["hide_in_share"]),
                    "member_seq": int(r["member_seq"]),
                }
            else:
                for field in (
                    "uid",
                    "uin",
                    "latest_group_card",
                    "latest_nickname",
                    "latest_title",
                ):
                    if existing[field] is None and r[field] is not None:
                        existing[field] = r[field]
                if bool(r["is_bot_candidate"]):
                    existing["is_bot_candidate"] = True

        result = [
            MemberProfile(
                group_id=self._dataset.group_id,
                member_key=MemberKey(mk),
                uid=str(data["uid"]) if data["uid"] is not None else None,
                uin=str(data["uin"]) if data["uin"] is not None else None,
                latest_group_card=(
                    str(data["latest_group_card"])
                    if data["latest_group_card"] is not None
                    else None
                ),
                latest_nickname=(
                    str(data["latest_nickname"]) if data["latest_nickname"] is not None else None
                ),
                latest_title=(
                    str(data["latest_title"]) if data["latest_title"] is not None else None
                ),
                custom_display_name=(
                    str(data["custom_display_name"])
                    if data["custom_display_name"] is not None
                    else None
                ),
                is_bot_candidate=bool(data["is_bot_candidate"]),
                bot_signals=tuple(sorted(signals_by_mk.get(mk, set()))),
                is_bot_confirmed=bool(data["is_bot_confirmed"]),
                hide_in_share=bool(data["hide_in_share"]),
                member_seq=int(data["member_seq"]) if isinstance(data["member_seq"], int) else 1,
            )
            for mk, data in grouped.items()
        ]
        # Order by first appearance inside the SELECTED imports, not by the group-wide sequence,
        # so another import's earlier arrival never reorders this dataset's member list.
        result.sort(key=lambda m: (first_seen[str(m.member_key)], str(m.member_key)))
        return result

    def iter_interactions(
        self,
        scope: InteractionScope = InteractionScope.ALL,
    ) -> Iterator[InteractionEdge]:
        """Stream dataset-scoped deduplicated interactions purely via SQL (O(1) RAM)."""
        if not self._dataset.import_ids:
            return
        cte, cte_params = self._selected_cte()
        win_sql, win_params = self._window_clause("s")
        confirmed_bots = {m.member_key for m in self.list_members() if m.is_bot_confirmed}
        yield from iter_dataset_interactions(
            self._db,
            self._dataset,
            selected_cte=cte,
            cte_params=cte_params,
            win_sql=win_sql,
            win_params=win_params,
            confirmed_bots=confirmed_bots,
            scope=scope,
        )
