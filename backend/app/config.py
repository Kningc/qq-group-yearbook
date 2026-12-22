"""Strongly-typed runtime configuration (local-only 127.0.0.1, AI disabled by default)."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class AppConfig(BaseModel):
    """Runtime settings injected explicitly via AppContainer."""

    model_config = ConfigDict(frozen=True)

    data_dir: Path = Field(default_factory=lambda: Path("data"))
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8765)
    timezone: str = Field(default="Asia/Shanghai")
    thumbnail_cache_max_bytes: int = Field(default=512 * 1024 * 1024)
    ai_enabled: bool = Field(default=False)
    allowed_import_roots: tuple[Path, ...] | None = Field(default=None)

    @property
    def db_path(self) -> Path:
        # Predates the current project name; renaming it would hide existing data.
        return self.data_dir / "qq_chat_report.db"
