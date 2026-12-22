"""Bounded disk LRU thumbnail cache for safe local visual enhancement (Class-C, ADR-003).

Invariants:
- Files are keyed strictly by validated `(group_id, md5, max_size)` -> `<sha256>.<ext>` inside
  `data_dir/thumbnails/`, NEVER using raw filenames or member names.
- Strict byte budget (`max_bytes`, default 512 MiB) enforced via deterministic LRU eviction.
- Read-only towards source `resources/`; clearing cache never affects any Class-A/B metric.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

_SAFE_MD5_RE = re.compile(r"^[0-9a-fA-F]{6,64}$")
_MAGIC_MIME: tuple[tuple[bytes, str, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"GIF87a", "image/gif", "gif"),
    (b"GIF89a", "image/gif", "gif"),
    (b"RIFF", "image/webp", "webp"),
)


@dataclass(frozen=True)
class ThumbnailArtifact:
    """Cached thumbnail payload and safe HTTP content metadata."""

    data: bytes
    media_type: str
    cache_hit: bool
    safe_filename: str


def validate_safe_md5(md5: str) -> str:
    """Validate MD5 asset identifier strictly to prevent path traversal."""
    cleaned = md5.strip().lower()
    if not _SAFE_MD5_RE.match(cleaned):
        raise ValueError(f"Invalid asset MD5 identifier: {md5!r}")
    return cleaned


def _detect_mime(raw: bytes) -> tuple[str, str]:
    for magic, mime, ext in _MAGIC_MIME:
        if raw.startswith(magic):
            return mime, ext
    return "application/octet-stream", "bin"


class BoundedThumbnailCache:
    """Disk-backed LRU thumbnail cache with strict size budget and one-click clear."""

    def __init__(self, cache_dir: Path, *, max_bytes: int = 512 * 1024 * 1024) -> None:
        self._dir = cache_dir
        self._max_bytes = max(1024, max_bytes)
        self._dir.mkdir(parents=True, exist_ok=True)

    @property
    def cache_dir(self) -> Path:
        return self._dir

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    def _entry_stem(self, group_id: str, md5: str, max_px: int) -> str:
        raw_key = f"{group_id}:{md5}:{max_px}".encode()
        return hashlib.sha256(raw_key).hexdigest()[:32]

    def _find_cached_file(self, stem: str) -> Path | None:
        if not self._dir.exists():
            return None
        for ext in ("webp", "png", "jpg", "gif", "bin"):
            cand = self._dir / f"{stem}.{ext}"
            if cand.is_file():
                return cand
        return None

    def get_or_create(
        self,
        *,
        group_id: str,
        md5: str,
        source_path: str,
        max_px: int = 320,
    ) -> ThumbnailArtifact:
        """Return cached thumbnail or safely generate from `source_path` and enforce LRU budget."""
        safe_md5 = validate_safe_md5(md5)
        self._dir.mkdir(parents=True, exist_ok=True)
        stem = self._entry_stem(group_id, safe_md5, max_px)

        cached = self._find_cached_file(stem)
        if cached is not None:
            os.utime(cached, None)
            data = cached.read_bytes()
            mime, ext = _detect_mime(data)
            return ThumbnailArtifact(
                data=data,
                media_type=mime,
                cache_hit=True,
                safe_filename=f"{safe_md5}.{ext}",
            )

        raw_bytes = Path(source_path).read_bytes()
        thumb_bytes, mime, ext = self._render_thumbnail(raw_bytes, max_px=max_px)

        if len(thumb_bytes) > self._max_bytes:
            return ThumbnailArtifact(
                data=thumb_bytes,
                media_type=mime,
                cache_hit=False,
                safe_filename=f"{safe_md5}.{ext}",
            )

        target = self._dir / f"{stem}.{ext}"
        tmp = self._dir / f"{stem}.{ext}.tmp"
        tmp.write_bytes(thumb_bytes)
        os.replace(tmp, target)
        self._evict_lru_if_needed(protected={target.name})

        return ThumbnailArtifact(
            data=thumb_bytes,
            media_type=mime,
            cache_hit=False,
            safe_filename=f"{safe_md5}.{ext}",
        )

    @staticmethod
    def _render_thumbnail(raw_bytes: bytes, *, max_px: int) -> tuple[bytes, str, str]:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                # Preserve animated GIF frames when small; otherwise emit clean WebP/PNG thumbnail
                if getattr(img, "is_animated", False) and len(raw_bytes) <= 512 * 1024:
                    return raw_bytes, "image/gif", "gif"
                rgb = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
                rgb.thumbnail((max_px, max_px))
                buf = io.BytesIO()
                rgb.save(buf, format="WEBP", quality=82, method=4)
                return buf.getvalue(), "image/webp", "webp"
        except (UnidentifiedImageError, OSError, ValueError):
            mime, ext = _detect_mime(raw_bytes)
            return raw_bytes, mime, ext

    def _evict_lru_if_needed(self, *, protected: set[str] | None = None) -> int:
        keep = protected or set()
        if not self._dir.exists():
            return 0
        entries: list[tuple[float, int, Path]] = []
        total_bytes = 0
        for p in self._dir.iterdir():
            if not p.is_file() or p.name.endswith(".tmp"):
                continue
            st = p.stat()
            total_bytes += st.st_size
            entries.append((st.st_mtime, st.st_size, p))

        if total_bytes <= self._max_bytes:
            return 0

        # Oldest mtime first (LRU)
        entries.sort(key=lambda item: (item[0], item[2].name))
        evicted = 0
        for _mtime, sz, p in entries:
            if total_bytes <= self._max_bytes:
                break
            if p.name in keep:
                continue
            try:
                p.unlink()
                total_bytes -= sz
                evicted += 1
            except OSError:
                continue
        return evicted

    def stats(self) -> tuple[int, int]:
        """Return `(file_count, total_bytes)` currently in thumbnail cache."""
        if not self._dir.exists():
            return 0, 0
        cnt = 0
        total = 0
        for p in self._dir.iterdir():
            if p.is_file() and not p.name.endswith(".tmp"):
                cnt += 1
                total += p.stat().st_size
        return cnt, total

    def clear(self) -> tuple[int, int]:
        """Remove all cached thumbnails and return `(removed_files, freed_bytes)`."""
        if not self._dir.exists():
            return 0, 0
        removed = 0
        freed = 0
        for p in list(self._dir.iterdir()):
            if not p.is_file():
                continue
            try:
                sz = p.stat().st_size
                p.unlink()
                removed += 1
                freed += sz
            except OSError:
                continue
        return removed, freed
