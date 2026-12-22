"""SQLite forward migration runner (.sql and .py) tracked via `schema_migrations`."""

from __future__ import annotations

import importlib
import sqlite3
import time
from pathlib import Path
from typing import Protocol

from app.storage.db import SqliteDatabase

_MIGRATIONS_DIR = Path(__file__).resolve().parent
_SKIP_PY_STEMS = frozenset({"__init__", "runner"})


class _PyMigrationModule(Protocol):
    def upgrade(self, conn: sqlite3.Connection) -> None: ...


def _discover_migrations() -> list[tuple[str, Path]]:
    entries: dict[str, Path] = {}
    for sql_file in _MIGRATIONS_DIR.glob("*.sql"):
        entries[sql_file.stem] = sql_file
    for py_file in _MIGRATIONS_DIR.glob("*.py"):
        if py_file.stem in _SKIP_PY_STEMS:
            continue
        entries[py_file.stem] = py_file
    return sorted(entries.items(), key=lambda kv: kv[0])


def run_migrations(db: SqliteDatabase) -> list[str]:
    """Apply all unapplied SQL and Python forward migrations in lexicographical order."""
    applied_now: list[str] = []
    migrations = _discover_migrations()

    with db.transaction() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at_ms INTEGER NOT NULL
            )
            """
        )
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        already_applied = {str(r["version"]) for r in rows}

        for version, path in migrations:
            if version in already_applied:
                continue
            if path.suffix == ".sql":
                script = path.read_text(encoding="utf-8")
                for stmt in _split_sql_statements(script):
                    conn.execute(stmt)
            elif path.suffix == ".py":
                mod: _PyMigrationModule = importlib.import_module(
                    f"app.storage.migrations.{version}"
                )
                mod.upgrade(conn)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at_ms) VALUES (?, ?)",
                (version, int(time.time() * 1000)),
            )
            applied_now.append(version)

    return applied_now


def list_applied_migrations(db: SqliteDatabase) -> list[str]:
    """Return all applied migration versions in order."""
    with db.read_connection() as conn:
        rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version ASC").fetchall()
        return [str(r["version"]) for r in rows]


def _split_sql_statements(script: str) -> list[str]:
    """Split a SQL script into executable statements, preserving BEGIN ... END; trigger blocks."""
    statements: list[str] = []
    buf: list[str] = []
    for line in script.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        candidate = "\n".join(buf).strip()
        if candidate.endswith(";") and sqlite3.complete_statement(candidate):
            statements.append(candidate)
            buf = []
    tail = "\n".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements
