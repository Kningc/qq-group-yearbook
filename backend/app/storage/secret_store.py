"""Owner-only local file for model API keys, kept out of SQLite, logs, and exports."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path


def mask_key(key: str) -> str:
    """Status hint for the UI; short keys reveal nothing."""
    return f"••••{key[-4:]}" if len(key) >= 16 else "••••"


class LocalSecretStore:
    """Stores `{slot: {origin, key}}`; a key is only returned for the origin it was given for."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def _load(self) -> dict[str, dict[str, str]]:
        if not self._path.is_file():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict[str, dict[str, str]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self._path.parent, 0o700)
        tmp = self._path.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        # Created owner-only from the first byte, never widened afterwards.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, self._path)

    def get(self, slot: str, origin: str) -> str | None:
        entry = self._load().get(slot)
        if not entry or entry.get("origin") != origin:
            return None
        return entry.get("key") or None

    def put(self, slot: str, origin: str, key: str) -> None:
        with self._lock:
            data = self._load()
            data[slot] = {"origin": origin, "key": key}
            self._save(data)

    def delete(self, slot: str) -> None:
        with self._lock:
            data = self._load()
            if data.pop(slot, None) is not None:
                self._save(data)
