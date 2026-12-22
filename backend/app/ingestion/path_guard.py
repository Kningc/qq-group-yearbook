"""Strict realpath whitelist guard preventing directory traversal and symlink escapes."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from app.domain.errors import PathTraversalError


def resolve_under_root(root_dir: Path, relative_path: str) -> Path:
    """Resolve `relative_path` under `root_dir`, rejecting traversal and symlink escapes."""
    if not relative_path or "\x00" in relative_path:
        raise PathTraversalError("Empty or invalid relative path", details={"path": relative_path})

    normalized = relative_path.replace("\\", "/")
    if normalized.startswith("/") or os.path.isabs(relative_path):
        raise PathTraversalError(
            f"Absolute path is forbidden inside export manifest: {relative_path}",
            details={"path": relative_path},
        )
    if len(normalized) >= 2 and normalized[1] == ":":
        raise PathTraversalError(
            f"Drive-qualified path is forbidden: {relative_path}",
            details={"path": relative_path},
        )

    parts = Path(normalized).parts
    if ".." in parts:
        raise PathTraversalError(
            f"Parent directory traversal is forbidden: {relative_path}",
            details={"path": relative_path},
        )

    root_real = Path(os.path.realpath(root_dir))
    candidate_real = Path(os.path.realpath(root_real / normalized))

    try:
        candidate_real.relative_to(root_real)
    except ValueError as exc:
        raise PathTraversalError(
            f"Resolved path escapes export root: {relative_path}",
            details={"path": relative_path},
        ) from exc

    return candidate_real


def validate_allowed_root(target_path: Path, allowed_roots: Sequence[Path] | None) -> Path:
    """Ensure `target_path` resides within at least one authorized root if configured."""
    target_real = Path(os.path.realpath(target_path))
    if not allowed_roots:
        return target_real

    for root in allowed_roots:
        root_real = Path(os.path.realpath(root))
        try:
            target_real.relative_to(root_real)
            return target_real
        except ValueError:
            continue

    raise PathTraversalError(
        "Target path is outside authorized import roots",
        details={"target": str(target_path)},
    )
