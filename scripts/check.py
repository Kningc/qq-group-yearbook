#!/usr/bin/env python3
"""One-command full QA pipeline for QQ-Chat-Report (backend + OpenAPI + frontend)."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV_BIN = ROOT / "backend" / ".venv" / "bin"


def _tool(name: str) -> str:
    candidate = VENV_BIN / name
    return str(candidate) if candidate.exists() else name


def _run(label: str, cmd: list[str], *, cwd: Path = ROOT) -> None:
    print(f"\n==> {label}")
    print(f"    $ {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=str(cwd), check=False)
    if proc.returncode != 0:
        print(f"\n[FAILED] {label} (exit code {proc.returncode})")
        raise SystemExit(proc.returncode)


def main() -> int:
    python_bin = _tool("python")
    ruff_bin = _tool("ruff")
    mypy_bin = _tool("mypy")
    pytest_bin = _tool("pytest")

    _run(
        "Backend Ruff Lint",
        [
            ruff_bin,
            "check",
            "--config",
            "backend/pyproject.toml",
            "backend/app",
            "backend/tests",
            "scripts",
        ],
    )
    _run(
        "Backend Ruff Format Check",
        [
            ruff_bin,
            "format",
            "--check",
            "--config",
            "backend/pyproject.toml",
            "backend/app",
            "backend/tests",
            "scripts",
        ],
    )
    _run(
        "Backend Mypy Strict",
        [mypy_bin, "--config-file", "backend/pyproject.toml", "backend/app"],
    )
    _run("Backend Pytest (incl. AST boundaries & privacy canary)", [pytest_bin, "backend/tests"])
    _run("OpenAPI -> TypeScript Drift Check", [python_bin, "scripts/sync_openapi.py", "--check"])
    _run(
        "Frontend Typecheck (vue-tsc --noEmit)",
        ["npm", "--prefix", "frontend", "run", "typecheck"],
    )
    _run("Frontend ESLint", ["npm", "--prefix", "frontend", "run", "lint"])
    _run("Frontend Vitest", ["npm", "--prefix", "frontend", "run", "test"])
    _run(
        "Frontend Production Build (workbench + offline singlefile)",
        ["npm", "--prefix", "frontend", "run", "build"],
    )

    print("\n[ALL CHECKS PASSED]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
