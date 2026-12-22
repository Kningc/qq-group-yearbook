"""SQLite repository for AI settings and model slots (never holds an API key)."""

from __future__ import annotations

import time

from app.domain.ai_models import AiSettings, AiSlot, AiSlotConfig
from app.storage.db import SqliteDatabase


def _now_ms() -> int:
    return int(time.time() * 1000)


class SqliteAiConfigRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def get_settings(self) -> AiSettings | None:
        with self._db.read_connection() as conn:
            row = conn.execute("SELECT settings_json FROM ai_settings WHERE id = 1").fetchone()
        return AiSettings.model_validate_json(str(row[0])) if row is not None else None

    def save_settings(self, settings: AiSettings) -> AiSettings:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ai_settings(id, settings_json, updated_at_ms) VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    settings_json = excluded.settings_json, updated_at_ms = excluded.updated_at_ms
                """,
                (settings.model_dump_json(), _now_ms()),
            )
        return settings

    def get_slot(self, slot: AiSlot) -> AiSlotConfig:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT config_json FROM ai_configs WHERE slot = ?", (slot.value,)
            ).fetchone()
        return (
            AiSlotConfig.model_validate_json(str(row[0]))
            if row is not None
            else AiSlotConfig(slot=slot)
        )

    def save_slot(self, config: AiSlotConfig) -> None:
        clean = config.model_copy(update={"has_api_key": False, "key_mask": ""})
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ai_configs(slot, config_json, updated_at_ms) VALUES (?, ?, ?)
                ON CONFLICT(slot) DO UPDATE SET
                    config_json = excluded.config_json, updated_at_ms = excluded.updated_at_ms
                """,
                (config.slot.value, clean.model_dump_json(), _now_ms()),
            )
