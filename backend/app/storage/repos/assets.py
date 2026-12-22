"""SQLite repository for multi-path local_assets and cross-import same-MD5 backfill resolver."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from app.domain.entities import LocalAsset
from app.domain.ids import GroupId, ImportId
from app.storage.db import SqliteDatabase


def _row_to_asset(row: sqlite3.Row) -> LocalAsset:
    return LocalAsset(
        group_id=GroupId(str(row["group_id"])),
        md5=str(row["md5"]),
        import_id=ImportId(str(row["import_id"])),
        asset_type=str(row["asset_type"]),
        sub_type=str(row["sub_type"]) if row["sub_type"] is not None else None,
        relative_path=str(row["relative_path"]),
        declared_size=int(row["declared_size"]) if row["declared_size"] is not None else None,
        width=int(row["width"]) if row["width"] is not None else None,
        height=int(row["height"]) if row["height"] is not None else None,
    )


class SqliteAssetRepository:
    """Stores candidate local media paths indexed by (group_id, md5, import_id, relative_path)."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def upsert_assets(self, assets: list[LocalAsset]) -> None:
        if not assets:
            return
        with self._db.transaction() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO local_assets(
                    group_id, md5, import_id, relative_path, asset_type, sub_type,
                    declared_size, width, height
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        a.group_id,
                        a.md5,
                        a.import_id,
                        a.relative_path,
                        a.asset_type,
                        a.sub_type,
                        a.declared_size,
                        a.width,
                        a.height,
                    )
                    for a in assets
                ],
            )

    def list_assets_by_md5(self, group_id: GroupId, md5: str) -> list[LocalAsset]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM local_assets WHERE group_id = ? AND md5 = ?",
                (group_id, md5.lower()),
            ).fetchall()
            return [_row_to_asset(r) for r in rows]

    def resolve_local_path(self, group_id: GroupId, md5: str) -> str | None:
        """Resolve an existing local file for `md5` across all candidate paths & committed imports.

        Enforces realpath whitelist containment under each import's `resource_root`.
        """
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT a.relative_path, i.resource_root
                FROM local_assets a
                JOIN imports i ON i.import_id = a.import_id
                WHERE a.group_id = ? AND a.md5 = ? AND i.status = 'committed'
                  AND i.resource_root IS NOT NULL
                ORDER BY i.imported_at_ms DESC, a.relative_path ASC
                """,
                (group_id, md5.lower()),
            ).fetchall()

        for row in rows:
            root_str = str(row["resource_root"])
            rel = str(row["relative_path"]).replace("\\", "/").lstrip("/")
            if ".." in Path(rel).parts or not rel:
                continue
            root_real = Path(os.path.realpath(root_str))
            if not root_real.is_dir():
                continue

            candidates = [root_real / rel]
            if rel.startswith("resources/"):
                candidates.append(root_real / rel[len("resources/") :])

            for cand in candidates:
                cand_real = Path(os.path.realpath(cand))
                try:
                    cand_real.relative_to(root_real)
                except ValueError:
                    continue
                if cand_real.is_file():
                    return str(cand_real)

        return None

    def resolve_batch_availability(
        self,
        group_id: GroupId,
        md5s: list[str],
        *,
        dataset_import_ids: tuple[ImportId, ...] = (),
    ) -> dict[str, tuple[bool, bool]]:
        """Batch-check local file existence per MD5 with same-MD5 cross-import backfill info.

        Returns `{md5_lower: (exists_anywhere_in_group, backfilled_from_other_import)}`.
        """
        unique_md5s = sorted({m.lower() for m in md5s if m})
        if not unique_md5s:
            return {}

        ds_imp_set = {str(i) for i in dataset_import_ids}
        candidates_by_md5: dict[str, list[tuple[str, str, str]]] = {m: [] for m in unique_md5s}

        with self._db.read_connection() as conn:
            chunk_size = 500
            for idx in range(0, len(unique_md5s), chunk_size):
                batch = unique_md5s[idx : idx + chunk_size]
                ph = ",".join("?" for _ in batch)
                rows = conn.execute(
                    f"""
                    SELECT a.md5, a.import_id, a.relative_path, i.resource_root
                    FROM local_assets a
                    JOIN imports i ON i.import_id = a.import_id
                    WHERE a.group_id = ?
                      AND a.md5 IN ({ph})
                      AND i.status = 'committed'
                      AND i.resource_root IS NOT NULL
                    ORDER BY i.imported_at_ms DESC, a.relative_path ASC
                    """,
                    [group_id, *batch],
                ).fetchall()
                for r in rows:
                    candidates_by_md5[str(r["md5"])].append(
                        (str(r["import_id"]), str(r["relative_path"]), str(r["resource_root"]))
                    )

        root_cache: dict[str, Path | None] = {}
        result: dict[str, tuple[bool, bool]] = {}

        for md5, rows_for_md5 in candidates_by_md5.items():
            found_in_dataset = False
            found_in_other = False
            for imp_id, raw_rel, root_str in rows_for_md5:
                rel = raw_rel.replace("\\", "/").lstrip("/")
                if not rel or ".." in Path(rel).parts:
                    continue
                if root_str not in root_cache:
                    rp = Path(os.path.realpath(root_str))
                    root_cache[root_str] = rp if rp.is_dir() else None
                root_real = root_cache[root_str]
                if root_real is None:
                    continue

                paths = [root_real / rel]
                if rel.startswith("resources/"):
                    paths.append(root_real / rel[len("resources/") :])
                hit = False
                for cand in paths:
                    cand_real = Path(os.path.realpath(cand))
                    try:
                        cand_real.relative_to(root_real)
                    except ValueError:
                        continue
                    if cand_real.is_file():
                        hit = True
                        break
                if hit:
                    if not ds_imp_set or imp_id in ds_imp_set:
                        found_in_dataset = True
                        break
                    found_in_other = True

            if found_in_dataset:
                result[md5] = (True, False)
            elif found_in_other:
                result[md5] = (True, True)
            else:
                result[md5] = (False, False)

        return result
