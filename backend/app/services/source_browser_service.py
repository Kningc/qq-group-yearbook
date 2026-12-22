"""Lists local folders so a user can pick an export instead of typing its path.

Only names are returned, never file contents, and only folders and `.json` files are listed.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from app.domain.errors import InvalidSourceError
from app.ingestion.path_guard import validate_allowed_root
from app.services.models import SourceBrowseEntry, SourceBrowseResult

MAX_ENTRIES = 500
_SHORTCUTS = (("下载", "Downloads"), ("文稿", "Documents"), ("桌面", "Desktop"))


class SourceBrowserService:
    def __init__(
        self, *, allowed_roots: Sequence[Path] | None = None, home: Path | None = None
    ) -> None:
        self._allowed_roots = tuple(allowed_roots) if allowed_roots else None
        self._home = home or Path.home()

    def browse(self, path: str | None = None) -> SourceBrowseResult:
        start = self._allowed_roots[0] if self._allowed_roots else self._home
        requested = Path(path).expanduser() if path and path.strip() else start
        if not requested.is_absolute():
            raise InvalidSourceError("请填写完整路径", details={"path": path})
        folder = validate_allowed_root(requested, self._allowed_roots)
        if folder.is_file():
            folder = folder.parent
        try:
            # Looking inside every folder of the home directory would make macOS ask for access
            # to each protected one, so exports are only recognised deeper down.
            look_inside = folder != Path(os.path.realpath(self._home))
            found = [_describe(item, look_inside) for item in os.scandir(folder)]
        except PermissionError:
            raise InvalidSourceError(
                "没有权限读取这个文件夹，请在系统设置里允许访问，或把导出文件移到别处",
                details={"path": str(folder)},
            ) from None
        except OSError:
            raise InvalidSourceError("找不到这个文件夹", details={"path": str(folder)}) from None
        entries = [e for e in found if e is not None]
        # Exports first, then folders, then files, each by name.
        entries.sort(key=lambda e: (e.kind != "export", e.kind == "json", e.name.casefold()))
        return SourceBrowseResult(
            path=str(folder),
            parent=self._parent(folder),
            is_export=_is_export(folder),
            entries=entries[:MAX_ENTRIES],
            truncated=len(entries) > MAX_ENTRIES,
            shortcuts=self._shortcuts(),
        )

    def _parent(self, folder: Path) -> str | None:
        if folder.parent == folder:
            return None
        if self._allowed_roots and folder in {
            Path(os.path.realpath(r)) for r in self._allowed_roots
        }:
            return None
        return str(folder.parent)

    def _shortcuts(self) -> list[tuple[str, str]]:
        if self._allowed_roots:
            return [(root.name or str(root), str(root)) for root in self._allowed_roots]
        found = [("主目录", str(self._home))]
        for label, name in _SHORTCUTS:
            if (self._home / name).is_dir():
                found.append((label, str(self._home / name)))
        return found


def _is_export(folder: Path) -> bool:
    try:
        return (folder / "manifest.json").is_file()
    except OSError:
        return False


def _describe(item: os.DirEntry[str], look_inside: bool) -> SourceBrowseEntry | None:
    if item.name.startswith("."):
        return None
    kind: Literal["export", "folder", "json"]
    try:
        if item.is_dir():
            kind = "export" if look_inside and _is_export(Path(item.path)) else "folder"
        elif item.is_file() and item.name.lower().endswith(".json"):
            kind = "json"
        else:
            return None
    except OSError:
        return None
    return SourceBrowseEntry(name=item.name, path=item.path, kind=kind)
