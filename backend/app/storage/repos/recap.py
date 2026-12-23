"""SQLite repository for Recap Plans and Zstd-compressed Analysis Snapshots."""

from __future__ import annotations

import sqlite3
from typing import Any

import orjson

from app.domain.enums import SnapshotStatus
from app.domain.ids import DatasetId, GroupId, PlanId, SnapshotId
from app.domain.recap_models import (
    RecapAiContent,
    RecapModuleConfig,
    RecapPersonalConfig,
    RecapPlan,
    RecapPrivacyOptions,
    RecapVersionPins,
    StoredSnapshotRecord,
)
from app.storage.codec import compress_bytes, decompress_bytes
from app.storage.db import SqliteDatabase


def _compress_json(payload: dict[str, Any]) -> bytes:
    raw = orjson.dumps(payload, option=orjson.OPT_SORT_KEYS)
    return compress_bytes(raw)


def _decompress_json(blob: bytes) -> dict[str, Any]:
    raw = decompress_bytes(blob)
    parsed = orjson.loads(raw)
    return parsed if isinstance(parsed, dict) else {}


def _row_to_snapshot(row: sqlite3.Row) -> StoredSnapshotRecord:
    pins_raw = orjson.loads(str(row["version_pins_json"] or "{}"))
    pins = RecapVersionPins.model_validate(pins_raw if isinstance(pins_raw, dict) else {})
    return StoredSnapshotRecord(
        snapshot_id=SnapshotId(str(row["snapshot_id"])),
        group_id=GroupId(str(row["group_id"])),
        dataset_id=DatasetId(str(row["dataset_id"])) if row["dataset_id"] is not None else None,
        status=SnapshotStatus(str(row["status"])),
        version_pins=pins,
        payload=_decompress_json(bytes(row["payload_zstd"])),
        source_imports_removed=bool(row["source_imports_removed"]),
        created_at_ms=int(row["created_at_ms"]),
        updated_at_ms=int(row["updated_at_ms"]),
    )


def _row_to_plan(row: sqlite3.Row) -> RecapPlan:
    modules_raw = orjson.loads(str(row["modules_json"] or "[]"))
    pinned_raw = orjson.loads(str(row["pinned_ids_json"] or "[]"))
    privacy_raw = orjson.loads(str(row["privacy_options_json"] or "{}"))
    pins_raw = orjson.loads(str(row["version_pins_json"] or "{}"))

    modules = tuple(
        RecapModuleConfig.model_validate(item)
        for item in (modules_raw if isinstance(modules_raw, list) else [])
    )
    pinned_ids = tuple(str(x) for x in (pinned_raw if isinstance(pinned_raw, list) else []))
    privacy = RecapPrivacyOptions.model_validate(
        privacy_raw if isinstance(privacy_raw, dict) else {}
    )
    pins = RecapVersionPins.model_validate(pins_raw if isinstance(pins_raw, dict) else {})

    return RecapPlan(
        plan_id=PlanId(str(row["plan_id"])),
        group_id=GroupId(str(row["group_id"])),
        dataset_id=DatasetId(str(row["dataset_id"])) if row["dataset_id"] is not None else None,
        snapshot_id=SnapshotId(str(row["snapshot_id"])) if row["snapshot_id"] is not None else None,
        title=str(row["title"]),
        subtitle=str(row["subtitle"] or ""),
        epilogue=str(row["epilogue"] or ""),
        period_mode=str(row["period_mode"] or "stage"),
        theme_id=str(row["theme_id"] or "yearbook"),
        status=SnapshotStatus(str(row["status"])),
        modules=modules,
        pinned_ids=pinned_ids,
        ai_content=RecapAiContent.model_validate_json(str(row["ai_content_json"] or "{}")),
        show_contents=bool(row["show_contents"]),
        personal=RecapPersonalConfig.model_validate_json(str(row["personal_json"] or "{}")),
        privacy_options=privacy,
        version_pins=pins,
        source_imports_removed=bool(row["source_imports_removed"]),
        plan_version=int(row["plan_version"]),
        created_at_ms=int(row["created_at_ms"]),
        updated_at_ms=int(row["updated_at_ms"]),
        frozen_at_ms=int(row["frozen_at_ms"]) if row["frozen_at_ms"] is not None else None,
    )


class SqliteRecapRepository:
    """Persists RecapPlan records and Zstd-compressed AnalysisSnapshots in SQLite."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def save_snapshot(self, record: StoredSnapshotRecord) -> StoredSnapshotRecord:
        blob = _compress_json(record.payload)
        pins_str = orjson.dumps(record.version_pins.model_dump(mode="json")).decode("utf-8")
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO analysis_snapshots(
                    snapshot_id, group_id, dataset_id, status, version_pins_json,
                    payload_zstd, source_imports_removed, created_at_ms, updated_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(snapshot_id) DO UPDATE SET
                    status = excluded.status,
                    version_pins_json = excluded.version_pins_json,
                    payload_zstd = excluded.payload_zstd,
                    source_imports_removed = excluded.source_imports_removed,
                    updated_at_ms = excluded.updated_at_ms
                """,
                (
                    str(record.snapshot_id),
                    str(record.group_id),
                    str(record.dataset_id) if record.dataset_id is not None else None,
                    record.status.value,
                    pins_str,
                    blob,
                    int(record.source_imports_removed),
                    record.created_at_ms,
                    record.updated_at_ms,
                ),
            )
            row = conn.execute(
                "SELECT * FROM analysis_snapshots WHERE snapshot_id = ?",
                (str(record.snapshot_id),),
            ).fetchone()
            assert row is not None
            return _row_to_snapshot(row)

    def get_snapshot(self, snapshot_id: SnapshotId) -> StoredSnapshotRecord | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM analysis_snapshots WHERE snapshot_id = ?",
                (str(snapshot_id),),
            ).fetchone()
            return _row_to_snapshot(row) if row is not None else None

    def save_plan(self, plan: RecapPlan) -> RecapPlan:
        modules_str = orjson.dumps([m.model_dump(mode="json") for m in plan.modules]).decode(
            "utf-8"
        )
        pinned_str = orjson.dumps(list(plan.pinned_ids)).decode("utf-8")
        privacy_str = orjson.dumps(plan.privacy_options.model_dump(mode="json")).decode("utf-8")
        pins_str = orjson.dumps(plan.version_pins.model_dump(mode="json")).decode("utf-8")
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO recap_plans(
                    plan_id, group_id, dataset_id, snapshot_id, title, subtitle, epilogue,
                    period_mode, theme_id, status, modules_json, pinned_ids_json,
                    privacy_options_json, version_pins_json, source_imports_removed,
                    plan_version, created_at_ms, updated_at_ms, frozen_at_ms, ai_content_json,
                    personal_json, show_contents
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plan_id) DO UPDATE SET
                    dataset_id = excluded.dataset_id,
                    snapshot_id = excluded.snapshot_id,
                    title = excluded.title,
                    subtitle = excluded.subtitle,
                    epilogue = excluded.epilogue,
                    period_mode = excluded.period_mode,
                    theme_id = excluded.theme_id,
                    status = excluded.status,
                    modules_json = excluded.modules_json,
                    pinned_ids_json = excluded.pinned_ids_json,
                    privacy_options_json = excluded.privacy_options_json,
                    version_pins_json = excluded.version_pins_json,
                    source_imports_removed = excluded.source_imports_removed,
                    plan_version = excluded.plan_version,
                    updated_at_ms = excluded.updated_at_ms,
                    frozen_at_ms = excluded.frozen_at_ms,
                    ai_content_json = excluded.ai_content_json,
                    personal_json = excluded.personal_json,
                    show_contents = excluded.show_contents
                """,
                (
                    str(plan.plan_id),
                    str(plan.group_id),
                    str(plan.dataset_id) if plan.dataset_id is not None else None,
                    str(plan.snapshot_id) if plan.snapshot_id is not None else None,
                    plan.title,
                    plan.subtitle,
                    plan.epilogue,
                    plan.period_mode,
                    plan.theme_id,
                    plan.status.value,
                    modules_str,
                    pinned_str,
                    privacy_str,
                    pins_str,
                    int(plan.source_imports_removed),
                    plan.plan_version,
                    plan.created_at_ms,
                    plan.updated_at_ms,
                    plan.frozen_at_ms,
                    plan.ai_content.model_dump_json(),
                    plan.personal.model_dump_json(),
                    int(plan.show_contents),
                ),
            )
            row = conn.execute(
                "SELECT * FROM recap_plans WHERE plan_id = ?", (str(plan.plan_id),)
            ).fetchone()
            assert row is not None
            return _row_to_plan(row)

    def get_plan(self, plan_id: PlanId) -> RecapPlan | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM recap_plans WHERE plan_id = ?", (str(plan_id),)
            ).fetchone()
            return _row_to_plan(row) if row is not None else None

    def list_plans_for_dataset(self, dataset_id: DatasetId) -> list[RecapPlan]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM recap_plans
                WHERE dataset_id = ?
                ORDER BY updated_at_ms DESC, plan_id ASC
                """,
                (str(dataset_id),),
            ).fetchall()
            return [_row_to_plan(r) for r in rows]

    def list_plans_for_group(self, group_id: GroupId) -> list[RecapPlan]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM recap_plans
                WHERE group_id = ?
                ORDER BY updated_at_ms DESC, plan_id ASC
                """,
                (str(group_id),),
            ).fetchall()
            return [_row_to_plan(r) for r in rows]

    def delete_snapshot(self, snapshot_id: SnapshotId) -> bool:
        """Delete a snapshot if no recap_plan references it."""
        with self._db.transaction() as conn:
            still_used = conn.execute(
                "SELECT 1 FROM recap_plans WHERE snapshot_id = ? LIMIT 1",
                (str(snapshot_id),),
            ).fetchone()
            if still_used is not None:
                return False
            cur = conn.execute(
                "DELETE FROM analysis_snapshots WHERE snapshot_id = ?",
                (str(snapshot_id),),
            )
            return cur.rowcount > 0

    def delete_plan(self, plan_id: PlanId) -> bool:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT group_id, snapshot_id FROM recap_plans WHERE plan_id = ?",
                (str(plan_id),),
            ).fetchone()
            if row is None:
                return False
            group_id = str(row["group_id"])
            snap_id = row["snapshot_id"]
            conn.execute("DELETE FROM recap_plans WHERE plan_id = ?", (str(plan_id),))
            if snap_id is not None:
                still_used = conn.execute(
                    "SELECT 1 FROM recap_plans WHERE snapshot_id = ? LIMIT 1",
                    (str(snap_id),),
                ).fetchone()
                if still_used is None:
                    conn.execute(
                        "DELETE FROM analysis_snapshots WHERE snapshot_id = ?",
                        (str(snap_id),),
                    )
            # Also sweep any unreferenced editing snapshots for this group
            conn.execute(
                """
                DELETE FROM analysis_snapshots
                WHERE group_id = ?
                  AND status = 'editing'
                  AND NOT EXISTS (
                      SELECT 1 FROM recap_plans rp
                      WHERE rp.snapshot_id = analysis_snapshots.snapshot_id
                  )
                """,
                (group_id,),
            )
            # If no plans remain for this group, sweep non-manual auto-cached privacy scrub rows
            has_remaining = conn.execute(
                "SELECT 1 FROM recap_plans WHERE group_id = ? LIMIT 1",
                (group_id,),
            ).fetchone()
            if has_remaining is None:
                ov_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                    "AND name = 'member_privacy_overrides'"
                ).fetchone()
                if ov_tbl is not None:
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
            return True
