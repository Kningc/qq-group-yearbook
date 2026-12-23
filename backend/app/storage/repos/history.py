"""SQLite queries for multi-import contribution, conflict audit, and member observations."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterator, Sequence
from itertools import groupby

import orjson

from app.domain.entities import Dataset
from app.domain.enums import MemberObservationField
from app.domain.history import (
    AffectedDataset,
    AffectedPlan,
    ConflictSource,
    DeleteImpact,
    ImportContribution,
    ImportOverlapPair,
    MediaPathDifference,
    MergeBreakdown,
    ObservedValue,
)
from app.domain.ids import DatasetId, GroupId, ImportId, MemberKey, MsgId
from app.storage.codec import decompress_message
from app.storage.db import SqliteDatabase
from app.storage.repos.reconcile import PRIORITY_ORDER_SQL


def _ph(items: Sequence[object]) -> str:
    return ",".join("?" for _ in items)


def _window(dataset: Dataset, column: str) -> tuple[str, list[object]]:
    clauses, params = ["1 = 1"], list[object]()
    if dataset.start_ts_ms is not None:
        clauses.append(f"{column} >= ?")
        params.append(dataset.start_ts_ms)
    if dataset.end_ts_ms is not None:
        clauses.append(f"{column} <= ?")
        params.append(dataset.end_ts_ms)
    return " AND ".join(clauses), params


# A message belongs to a dataset window when its EFFECTIVE variant does; every count of the
# history view shares this rule so totals, overlaps, conflicts, and audits always reconcile.
_WINNER_TS = f"""
    FIRST_VALUE(mv.ts_ms) OVER (PARTITION BY ms.msg_id ORDER BY {PRIORITY_ORDER_SQL})
"""

_JOINED_SOURCES = """
    message_sources ms
    JOIN imports i ON i.import_id = ms.import_id
    JOIN message_variants mv
      ON mv.group_id = ms.group_id AND mv.msg_id = ms.msg_id
     AND mv.variant_hash = ms.variant_hash
"""


class SqliteHistoryRepository:
    """Read-only multi-import history queries, always scoped to explicit import ids."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def merge_breakdown(self, dataset: Dataset) -> MergeBreakdown:
        """Per-import effective contribution plus pairwise overlap within the dataset window."""
        imp_ids = [str(i) for i in dataset.import_ids]
        win, win_params = _window(dataset, "ts_ms")
        with self._db.read_connection() as conn:
            conn.execute(
                f"""
                CREATE TEMP TABLE merge_src AS
                SELECT ms.msg_id, ms.import_id, {_WINNER_TS} AS ts_ms,
                       ROW_NUMBER() OVER (
                           PARTITION BY ms.msg_id ORDER BY {PRIORITY_ORDER_SQL}
                       ) AS rn,
                       COUNT(*) OVER (PARTITION BY ms.msg_id) AS n_src
                FROM {_JOINED_SOURCES}
                WHERE ms.group_id = ? AND ms.import_id IN ({_ph(imp_ids)})
                  AND i.status = 'committed'
                """,
                [dataset.group_id, *imp_ids],
            )
            total = conn.execute(
                f"""
                SELECT COUNT(*) AS u, COALESCE(SUM(n_src > 1), 0) AS o
                FROM merge_src WHERE rn = 1 AND {win}
                """,
                win_params,
            ).fetchone()
            excluded = conn.execute(
                f"SELECT COUNT(*) AS c FROM merge_src WHERE NOT ({win})", win_params
            ).fetchone()
            bounds = conn.execute(
                "SELECT MIN(ts_ms) AS t0, MAX(ts_ms) AS t1 FROM merge_src WHERE rn = 1"
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT import_id, COUNT(*) AS cnt, SUM(n_src = 1) AS excl,
                       SUM(n_src > 1) AS shared, SUM(rn = 1) AS eff,
                       MIN(ts_ms) AS t0, MAX(ts_ms) AS t1
                FROM merge_src WHERE {win}
                GROUP BY import_id
                """,
                win_params,
            ).fetchall()
            pair_rows = conn.execute(
                f"""
                WITH shared AS (
                    SELECT msg_id, import_id FROM merge_src WHERE n_src > 1 AND {win}
                )
                SELECT a.import_id AS ia, b.import_id AS ib, COUNT(*) AS cnt
                FROM shared a JOIN shared b
                  ON a.msg_id = b.msg_id AND a.import_id < b.import_id
                GROUP BY a.import_id, b.import_id
                """,
                win_params,
            ).fetchall()

        unique = int(total["u"])
        overlapped = int(total["o"])
        by_import = {str(r["import_id"]): r for r in rows}
        contributions = []
        for iid in imp_ids:
            r = by_import.get(iid)
            eff = int(r["eff"]) if r is not None else 0
            contributions.append(
                ImportContribution(
                    import_id=ImportId(iid),
                    source_unique_count=int(r["cnt"]) if r is not None else 0,
                    exclusive_count=int(r["excl"]) if r is not None else 0,
                    shared_count=int(r["shared"]) if r is not None else 0,
                    effective_count=eff,
                    effective_share=eff / unique if unique else 0.0,
                    first_ts_ms=int(r["t0"]) if r is not None else None,
                    last_ts_ms=int(r["t1"]) if r is not None else None,
                )
            )
        shared_by_pair = {frozenset((str(r["ia"]), str(r["ib"]))): int(r["cnt"]) for r in pair_rows}
        overlaps = []
        for idx, a in enumerate(contributions):
            for b in contributions[idx + 1 :]:
                shared = shared_by_pair.get(frozenset((str(a.import_id), str(b.import_id))), 0)
                union = a.source_unique_count + b.source_unique_count - shared
                overlaps.append(
                    ImportOverlapPair(
                        import_a=a.import_id,
                        import_b=b.import_id,
                        shared_count=shared,
                        jaccard=shared / union if union else 0.0,
                        share_of_a=shared / a.source_unique_count if a.source_unique_count else 0.0,
                        share_of_b=shared / b.source_unique_count if b.source_unique_count else 0.0,
                    )
                )
        return MergeBreakdown(
            unique_message_count=unique,
            overlapped_message_count=overlapped,
            overlap_rate=overlapped / unique if unique else 0.0,
            window_excluded_record_count=int(excluded["c"]),
            contributions=tuple(contributions),
            overlaps=tuple(overlaps),
            first_ts_ms=bounds["t0"],
            last_ts_ms=bounds["t1"],
        )

    def iter_valid_timestamps(self, dataset: Dataset) -> Iterator[int]:
        """Timestamps of effective valid messages without decompressing any payload."""
        imp_ids = [str(i) for i in dataset.import_ids]
        win, win_params = _window(dataset, "ts_ms")
        with self._db.read_connection() as conn:
            for r in conn.execute(
                f"""
                SELECT ts_ms FROM (
                    SELECT mv.ts_ms, mv.is_valid,
                           ROW_NUMBER() OVER (
                               PARTITION BY ms.msg_id ORDER BY {PRIORITY_ORDER_SQL}
                           ) AS rn
                    FROM {_JOINED_SOURCES}
                    WHERE ms.group_id = ? AND ms.import_id IN ({_ph(imp_ids)})
                      AND i.status = 'committed'
                ) WHERE rn = 1 AND is_valid = 1 AND {win}
                """,
                [dataset.group_id, *imp_ids, *win_params],
            ):
                yield int(r["ts_ms"])

    def count_conflicting_messages(self, dataset: Dataset) -> int:
        """Effective in-window messages with several variants among the SELECTED imports only."""
        imp_ids = [str(i) for i in dataset.import_ids]
        if len(imp_ids) < 2:
            return 0
        win, win_params = _window(dataset, "ts_ms")
        with self._db.read_connection() as conn:
            row = conn.execute(
                f"""
                SELECT COUNT(*) AS c FROM (
                    SELECT msg_id FROM (
                        SELECT ms.msg_id, ms.variant_hash, {_WINNER_TS} AS ts_ms
                        FROM {_JOINED_SOURCES}
                        WHERE ms.group_id = ? AND ms.import_id IN ({_ph(imp_ids)})
                          AND i.status = 'committed'
                    ) WHERE {win}
                    GROUP BY msg_id
                    HAVING COUNT(DISTINCT variant_hash) > 1
                )
                """,
                [dataset.group_id, *imp_ids, *win_params],
            ).fetchone()
        return int(row["c"])

    def iter_conflicts(self, dataset: Dataset) -> Iterator[list[ConflictSource]]:
        """Yield every conflicting message with its sources in arbitration order (winner first)."""
        imp_ids = [str(i) for i in dataset.import_ids]
        if len(imp_ids) < 2:
            return
        scope = [dataset.group_id, *imp_ids]
        win, win_params = _window(dataset, "w.ts_ms")
        with self._db.read_connection() as conn:
            cur = conn.execute(
                f"""
                WITH src AS (
                    SELECT ms.msg_id, ms.import_id, mv.ts_ms, mv.normalized_payload_zstd,
                           ROW_NUMBER() OVER (
                               PARTITION BY ms.msg_id ORDER BY {PRIORITY_ORDER_SQL}
                           ) AS rn
                    FROM {_JOINED_SOURCES}
                    WHERE ms.group_id = ? AND ms.import_id IN ({_ph(imp_ids)})
                      AND i.status = 'committed'
                      AND ms.msg_id IN (
                          SELECT s2.msg_id FROM message_sources s2
                          JOIN imports i2 ON i2.import_id = s2.import_id
                          WHERE s2.group_id = ? AND s2.import_id IN ({_ph(imp_ids)})
                            AND i2.status = 'committed'
                          GROUP BY s2.msg_id
                          HAVING COUNT(DISTINCT s2.variant_hash) > 1
                      )
                )
                SELECT s.msg_id, s.import_id, s.normalized_payload_zstd
                FROM src s JOIN src w ON w.msg_id = s.msg_id AND w.rn = 1
                WHERE {win}
                ORDER BY w.ts_ms ASC, s.msg_id ASC, s.rn ASC
                """,
                [*scope, *scope, *win_params],
            )
            for _mid, group in groupby(cur, key=lambda r: str(r["msg_id"])):
                yield [
                    ConflictSource(
                        msg_id=MsgId(str(r["msg_id"])),
                        import_id=ImportId(str(r["import_id"])),
                        message=decompress_message(bytes(r["normalized_payload_zstd"])),
                    )
                    for r in group
                ]

    def list_media_path_differences(self, dataset: Dataset) -> list[MediaPathDifference]:
        """MD5s recorded by two or more selected imports under different relative path sets."""
        imp_ids = [str(i) for i in dataset.import_ids]
        if len(imp_ids) < 2:
            return []
        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT a.md5, a.import_id, a.relative_path, a.asset_type, a.sub_type
                FROM local_assets a JOIN imports i ON i.import_id = a.import_id
                WHERE a.group_id = ? AND a.import_id IN ({_ph(imp_ids)})
                  AND i.status = 'committed'
                ORDER BY a.md5, a.relative_path
                """,
                [dataset.group_id, *imp_ids],
            ).fetchall()
        result: list[MediaPathDifference] = []
        for md5, group in groupby(rows, key=lambda r: str(r["md5"])):
            items = list(group)
            paths: dict[ImportId, list[str]] = defaultdict(list)
            for r in items:
                paths[ImportId(str(r["import_id"]))].append(str(r["relative_path"]))
            if len(paths) < 2 or len({tuple(p) for p in paths.values()}) < 2:
                continue
            sub = items[0]["sub_type"]
            result.append(
                MediaPathDifference(
                    md5=md5,
                    asset_type=str(items[0]["asset_type"]),
                    sub_type=str(sub) if sub is not None else None,
                    paths_by_import={k: tuple(v) for k, v in paths.items()},
                )
            )
        return result

    def list_observed_values(
        self, group_id: GroupId, import_ids: Sequence[ImportId]
    ) -> tuple[list[ObservedValue], dict[ImportId, set[MemberKey]]]:
        """Observed card/nickname/title values plus which members spoke in each import."""
        if not import_ids:
            return [], {}
        params = [group_id, *import_ids]
        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT member_key, import_id, field_type, value FROM member_observations
                WHERE group_id = ? AND import_id IN ({_ph(import_ids)})
                ORDER BY member_key, field_type, import_id, value
                """,
                params,
            ).fetchall()
            present_rows = conn.execute(
                f"""
                SELECT import_id, member_key FROM member_import_profiles
                WHERE group_id = ? AND import_id IN ({_ph(import_ids)})
                """,
                params,
            ).fetchall()
        present: dict[ImportId, set[MemberKey]] = {i: set() for i in import_ids}
        for r in present_rows:
            present[ImportId(str(r["import_id"]))].add(MemberKey(str(r["member_key"])))
        return [
            ObservedValue(
                member_key=MemberKey(str(r["member_key"])),
                import_id=ImportId(str(r["import_id"])),
                field_type=MemberObservationField(str(r["field_type"])),
                value=str(r["value"]),
            )
            for r in rows
        ], present

    def count_shared_messages(self, first: Dataset, second: Dataset) -> int:
        """Message ids both same-group datasets show: arbitrate each side, then apply its window."""
        if first.group_id != second.group_id:
            raise ValueError("Shared messages are only defined inside one group")

        def scope(ds: Dataset) -> tuple[str, list[object]]:
            win, params = _window(ds, "ts_ms")
            sql = f"""
                SELECT DISTINCT msg_id FROM (
                    SELECT ms.msg_id, {_WINNER_TS} AS ts_ms FROM {_JOINED_SOURCES}
                    WHERE ms.group_id = ? AND ms.import_id IN ({_ph(ds.import_ids)})
                      AND i.status = 'committed'
                ) WHERE {win}
            """
            return sql, [ds.group_id, *ds.import_ids, *params]

        sql_a, params_a = scope(first)
        sql_b, params_b = scope(second)
        with self._db.read_connection() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS c FROM ({sql_a} INTERSECT {sql_b})", [*params_a, *params_b]
            ).fetchone()
        return int(row["c"])

    def delete_impact(
        self,
        group_id: GroupId,
        import_id: ImportId,
        *,
        quoting_plan_ids: Collection[str] = (),
        uncertain_plan_ids: Collection[str] = (),
    ) -> DeleteImpact:
        """Dry-run the exact effect of deleting `import_id` without modifying anything."""
        with self._db.read_connection() as conn:
            row = conn.execute(
                f"""
                WITH mine AS (
                    SELECT msg_id FROM message_sources WHERE import_id = ? AND group_id = ?
                ), ranked AS (
                    SELECT ms.msg_id, ms.import_id, ms.variant_hash,
                           ROW_NUMBER() OVER w AS rn,
                           COUNT(*) OVER (PARTITION BY ms.msg_id) AS n_src,
                           LEAD(ms.variant_hash) OVER w AS next_hash
                    FROM message_sources ms JOIN imports i ON i.import_id = ms.import_id
                    WHERE ms.group_id = ? AND i.status = 'committed'
                      AND ms.msg_id IN (SELECT msg_id FROM mine)
                    WINDOW w AS (PARTITION BY ms.msg_id ORDER BY {PRIORITY_ORDER_SQL})
                )
                SELECT
                    COALESCE(SUM(n_src = 1), 0) AS excl,
                    COALESCE(SUM(n_src > 1), 0) AS shared,
                    COALESCE(SUM(rn = 1 AND n_src > 1 AND next_hash != variant_hash), 0) AS rollb
                FROM ranked WHERE import_id = ?
                """,
                (import_id, group_id, group_id, import_id),
            ).fetchone()
            asset_row = conn.execute(
                """
                SELECT COUNT(DISTINCT md5) AS c FROM local_assets a
                WHERE a.group_id = ? AND a.import_id = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM local_assets b
                      WHERE b.group_id = a.group_id AND b.md5 = a.md5
                        AND b.import_id != a.import_id
                  )
                """,
                (group_id, import_id),
            ).fetchone()
            member_row = conn.execute(
                """
                SELECT COUNT(*) AS c FROM member_import_profiles p
                WHERE p.group_id = ? AND p.import_id = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM member_import_profiles q
                      WHERE q.group_id = p.group_id AND q.member_key = p.member_key
                        AND q.import_id != p.import_id
                  )
                """,
                (group_id, import_id),
            ).fetchone()
            ds_rows = conn.execute(
                """
                SELECT dataset_id, name, import_ids_json FROM datasets
                WHERE group_id = ? ORDER BY created_at_ms DESC
                """,
                (group_id,),
            ).fetchall()
            plan_rows = conn.execute(
                """
                SELECT plan_id, title, status, version_pins_json FROM recap_plans
                WHERE group_id = ? ORDER BY updated_at_ms DESC, plan_id ASC
                """,
                (group_id,),
            ).fetchall()

        datasets = []
        for r in ds_rows:
            ids = [str(i) for i in orjson.loads(str(r["import_ids_json"] or "[]"))]
            if str(import_id) in ids:
                datasets.append(
                    AffectedDataset(
                        dataset_id=DatasetId(str(r["dataset_id"])),
                        name=str(r["name"]),
                        remaining_import_count=len([i for i in ids if i != str(import_id)]),
                    )
                )
        plans, uncertain = [], []
        for r in plan_rows:
            plan = AffectedPlan(
                plan_id=str(r["plan_id"]), title=str(r["title"]), status=str(r["status"])
            )
            listed = orjson.loads(str(r["version_pins_json"] or "{}")).get("import_ids") or []
            if str(import_id) in map(str, listed) or plan.plan_id in quoting_plan_ids:
                plans.append(plan)
            elif plan.plan_id in uncertain_plan_ids:
                uncertain.append(plan)
        return DeleteImpact(
            import_id=import_id,
            exclusive_message_count=int(row["excl"]),
            shared_message_count=int(row["shared"]),
            variant_rollback_count=int(row["rollb"]),
            exclusive_asset_count=int(asset_row["c"]),
            exclusive_member_count=int(member_row["c"]),
            datasets=tuple(datasets),
            plans=tuple(plans),
            uncertain_plans=tuple(uncertain),
        )
