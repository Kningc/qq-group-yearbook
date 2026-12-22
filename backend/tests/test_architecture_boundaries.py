"""AST-based architectural dependency boundary, privacy schema, and hygiene guardrails."""

from __future__ import annotations

import ast
from pathlib import Path

from app.config import AppConfig
from app.domain.entities import CanonicalMessage, MemberProfile
from app.storage.db import SqliteDatabase
from app.storage.migrations.runner import run_migrations

APP_ROOT = Path(__file__).resolve().parent.parent / "app"

# Hard forbidden imports per layer (mirrors docs/开发指南.md §2)
FORBIDDEN_IMPORTS: dict[str, set[str]] = {
    "domain": {
        "fastapi",
        "starlette",
        "uvicorn",
        "sqlite3",
        "orjson",
        "ijson",
        "zstandard",
        "jieba",
        "networkx",
        "os",
        "io",
        "pathlib",
        "app.ingestion",
        "app.storage",
        "app.governance",
        "app.nlp",
        "app.measure",
        "app.composite",
        "app.recap",
        "app.ai",
        "app.jobs",
        "app.services",
        "app.api",
        "app.container",
        "app.main",
    },
    "ingestion": {
        "sqlite3",
        "fastapi",
        "app.storage",
        "app.api",
        "app.recap",
        "app.ai",
        "app.services",
    },
    "storage": {
        "fastapi",
        "app.api",
        "app.measure",
        "app.recap",
        "app.ai",
        "app.ingestion",
    },
    "governance": {
        "sqlite3",
        "fastapi",
        "app.storage",
        "app.api",
        "app.ai",
    },
    "nlp": {
        "sqlite3",
        "fastapi",
        "os",
        "pathlib",
        "app.storage",
        "app.api",
        "app.recap",
        "app.ai",
    },
    "measure": {
        "sqlite3",
        "fastapi",
        "app.storage",
        "app.api",
        "app.ai",
        "app.recap",
    },
    "composite": {
        "sqlite3",
        "fastapi",
        "app.storage",
        "app.api",
        "app.recap",
        "app.ai",
    },
    "recap": {
        "sqlite3",
        "fastapi",
        "app.storage",
        "app.api",
        "app.ai",
    },
    "ai": {
        "sqlite3",
        "fastapi",
        "starlette",
        "uvicorn",
        "os",
        "pathlib",
        "app.storage",
        "app.api",
        "app.recap",
        "app.measure",
        "app.nlp",
        "app.ingestion",
        "app.jobs",
        "app.services",
        "app.container",
        "app.main",
    },
    "services": {
        "fastapi",
        "starlette",
        "uvicorn",
        "app.api",
    },
    "api": {
        "sqlite3",
        "app.storage",
        "app.ingestion",
        "app.governance",
        "app.nlp",
        "app.measure",
        "app.composite",
        "app.recap",
        "app.ai",
    },
}

# Modules forbidden from disk IO / AssetResolver (Class-A pure domain & fact metrics)
NO_DISK_IO_LAYERS = {"domain"}
DISK_IO_CALLS = {"open"}


def _collect_imports(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    return imported


def _matches_forbidden(module_name: str, forbidden: set[str]) -> str | None:
    for rule in forbidden:
        if module_name == rule or module_name.startswith(f"{rule}."):
            return rule
    return None


def test_layer_import_boundaries() -> None:
    """Every module under backend/app/ must obey the strict Hexagonal dependency matrix."""
    violations: list[str] = []
    for layer, forbidden in FORBIDDEN_IMPORTS.items():
        layer_dir = APP_ROOT / layer
        if not layer_dir.exists():
            continue
        for py_file in sorted(layer_dir.rglob("*.py")):
            for mod in _collect_imports(py_file):
                hit = _matches_forbidden(mod, forbidden)
                if hit:
                    rel = py_file.relative_to(APP_ROOT)
                    violations.append(f"{rel}: imports forbidden '{mod}' (rule: {hit})")
    assert not violations, "Architecture boundary violations:\n" + "\n".join(violations)


# The AI layer is an allowlist, not only a denylist: new packages stay out until reviewed.
AI_ALLOWED_APP_IMPORTS = ("app.ai", "app.domain", "app.governance", "app.composite")
NETWORK_MODULES = {
    "httpx",
    "httpx2",
    "requests",
    "urllib.request",
    "http",
    "socket",
    "aiohttp",
    "ssl",
}
# container/main only pass a test transport through; gateway is the only caller.
NETWORK_ALLOWED = {"ai/gateway.py", "container.py", "main.py"}


def test_ai_layer_allowlist_and_single_network_exit() -> None:
    """ai/ sees only its three layers, and one module in the application can open a socket."""
    violations: list[str] = []
    for py_file in sorted(APP_ROOT.rglob("*.py")):
        rel = py_file.relative_to(APP_ROOT).as_posix()
        for mod in _collect_imports(py_file):
            outside = not any(mod == a or mod.startswith(f"{a}.") for a in AI_ALLOWED_APP_IMPORTS)
            if rel.startswith("ai/") and mod.split(".")[0] == "app" and outside:
                violations.append(f"{rel}: ai/ imports '{mod}'")
            if _matches_forbidden(mod, NETWORK_MODULES) and rel not in NETWORK_ALLOWED:
                violations.append(f"{rel}: network import '{mod}'")
    assert not violations, "AI boundary violations:\n" + "\n".join(violations)


def test_domain_and_class_a_no_disk_io() -> None:
    """Domain layer and Class-A FACT metric modules must never invoke disk IO."""
    violations: list[str] = []
    for layer in NO_DISK_IO_LAYERS:
        layer_dir = APP_ROOT / layer
        if not layer_dir.exists():
            continue
        for py_file in sorted(layer_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in DISK_IO_CALLS
                ):
                    violations.append(f"{py_file.relative_to(APP_ROOT)}: calls {node.func.id}()")

    # Also enforce no disk IO if measure/domains exists in later milestones.
    measure_dir = APP_ROOT / "measure" / "domains"
    if measure_dir.exists():
        for py_file in sorted(measure_dir.rglob("*.py")):
            if py_file.name == "group_qa.py":
                continue  # group_qa may host Class-B diagnostic availability helpers
            for mod in _collect_imports(py_file):
                if _matches_forbidden(mod, {"os", "pathlib", "sqlite3", "app.storage"}):
                    violations.append(
                        f"{py_file.relative_to(APP_ROOT)}: Class-A domain imports '{mod}'"
                    )

    assert not violations, "Disk IO boundary violations:\n" + "\n".join(violations)


def test_no_god_files() -> None:
    """Every Python file in backend/app/ must stay <= 500 lines."""
    oversized: list[str] = []
    for py_file in sorted(APP_ROOT.rglob("*.py")):
        line_count = len(py_file.read_text(encoding="utf-8").splitlines())
        if line_count > 500:
            oversized.append(f"{py_file.relative_to(APP_ROOT)}: {line_count} lines (> 500)")
    assert not oversized, "God-file violations:\n" + "\n".join(oversized)


def test_privacy_schema_and_runtime_defaults(tmp_path: Path) -> None:
    """Verify zero remark fields in models/SQLite and local-only / AI-off runtime defaults."""
    assert "remark" not in CanonicalMessage.model_fields
    assert "sender_name" not in CanonicalMessage.model_fields
    assert "remark" not in MemberProfile.model_fields

    cfg = AppConfig(data_dir=tmp_path)
    assert cfg.host == "127.0.0.1"
    assert cfg.ai_enabled is False

    db = SqliteDatabase(cfg.db_path)
    run_migrations(db)
    with db.read_connection() as conn:
        cols = [str(r["name"]) for r in conn.execute("PRAGMA table_info(members)").fetchall()]
    assert "remark" not in cols
