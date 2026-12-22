"""SQLite repository for logical datasets."""

from __future__ import annotations

import sqlite3

import orjson

from app.domain.entities import Dataset
from app.domain.errors import NotFoundError
from app.domain.ids import DatasetId, GroupId, ImportId
from app.storage.db import SqliteDatabase
from app.storage.repos.dataset_view import SqliteDatasetView
from app.storage.repos.members import SqliteMemberRepository
from app.storage.repos.pin_hygiene import capture_pin_variants, purge_stale_pins


def _row_to_dataset(row: sqlite3.Row) -> Dataset:
    raw_imports = orjson.loads(str(row["import_ids_json"]))
    raw_preset = orjson.loads(str(row["filter_preset_json"] or "{}"))
    return Dataset(
        dataset_id=DatasetId(str(row["dataset_id"])),
        group_id=GroupId(str(row["group_id"])),
        name=str(row["name"]),
        import_ids=tuple(ImportId(str(i)) for i in raw_imports),
        start_ts_ms=int(row["start_ts_ms"]) if row["start_ts_ms"] is not None else None,
        end_ts_ms=int(row["end_ts_ms"]) if row["end_ts_ms"] is not None else None,
        filter_preset_json=raw_preset if isinstance(raw_preset, dict) else {},
        created_at_ms=int(row["created_at_ms"]),
    )


class SqliteDatasetRepository:
    """Persists logical datasets and opens O(1)-RAM variant-aware DatasetView instances."""

    def __init__(self, db: SqliteDatabase, member_repo: SqliteMemberRepository) -> None:
        self._db = db
        self._member_repo = member_repo

    def create_dataset(self, dataset: Dataset) -> Dataset:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO datasets(
                    dataset_id, group_id, name, import_ids_json,
                    start_ts_ms, end_ts_ms, filter_preset_json, created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset.dataset_id,
                    dataset.group_id,
                    dataset.name,
                    orjson.dumps(list(dataset.import_ids)).decode("utf-8"),
                    dataset.start_ts_ms,
                    dataset.end_ts_ms,
                    orjson.dumps(dataset.filter_preset_json).decode("utf-8"),
                    dataset.created_at_ms,
                ),
            )
            row = conn.execute(
                "SELECT * FROM datasets WHERE dataset_id = ?", (dataset.dataset_id,)
            ).fetchone()
            assert row is not None
            return _row_to_dataset(row)

    def update_dataset(self, dataset: Dataset) -> Dataset:
        """Persist edits and drop pins quoting messages the edited scope no longer shows."""
        with self._db.transaction() as conn:
            group_id = str(dataset.group_id)
            baseline = capture_pin_variants(conn, group_id)
            cur = conn.execute(
                """
                UPDATE datasets
                SET name = ?, import_ids_json = ?, start_ts_ms = ?, end_ts_ms = ?
                WHERE dataset_id = ? AND group_id = ?
                """,
                (
                    dataset.name,
                    orjson.dumps(list(dataset.import_ids)).decode("utf-8"),
                    dataset.start_ts_ms,
                    dataset.end_ts_ms,
                    dataset.dataset_id,
                    group_id,
                ),
            )
            if cur.rowcount == 0:
                raise NotFoundError(f"Dataset not found: {dataset.dataset_id}")
            purge_stale_pins(conn, group_id, baseline)
            row = conn.execute(
                "SELECT * FROM datasets WHERE dataset_id = ?", (dataset.dataset_id,)
            ).fetchone()
            assert row is not None
            return _row_to_dataset(row)

    def get_dataset(self, dataset_id: DatasetId) -> Dataset | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM datasets WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
            return _row_to_dataset(row) if row is not None else None

    def list_datasets(self, group_id: GroupId) -> list[Dataset]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM datasets WHERE group_id = ? ORDER BY created_at_ms DESC",
                (group_id,),
            ).fetchall()
            return [_row_to_dataset(r) for r in rows]

    def open_view(self, dataset_id: DatasetId) -> SqliteDatasetView:
        dataset = self.get_dataset(dataset_id)
        if dataset is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        return SqliteDatasetView(self._db, self._member_repo, dataset)

    def open_view_for_dataset(self, dataset: Dataset) -> SqliteDatasetView:
        return SqliteDatasetView(self._db, self._member_repo, dataset)
