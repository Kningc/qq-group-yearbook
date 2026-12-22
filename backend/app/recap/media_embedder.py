"""Controlled local sticker thumbnail embedder for offline HTML / ZIP / Poster exports."""

from __future__ import annotations

import base64
import io
import re
from collections.abc import Callable, Sequence
from pathlib import Path

from PIL import Image

_MD5_RE = re.compile(r"^[0-9a-f]{32}$")


def embed_controlled_stickers(
    candidate_md5s: Sequence[str],
    *,
    asset_resolver: Callable[[str], str | None] | None,
    enabled: bool,
    max_px: int = 192,
    max_total_bytes: int = 1_500_000,
) -> tuple[dict[str, str], int]:
    """Compress and base64-encode top sticker thumbnails within strict dimension & byte caps.

    - Returns `({}, 0)` immediately when `enabled` is False or no resolver is provided.
    - Never embeds ordinary chat photos unless explicitly included as sticker MD5s.
    - Gracefully skips missing or unreadable local files (e.g. deleted `resources/`).
    - Never returns any host file path.
    """
    if not enabled or asset_resolver is None or max_total_bytes <= 0:
        return {}, 0

    clamped_px = max(48, min(512, int(max_px)))
    embedded: dict[str, str] = {}
    total_bytes = 0
    seen: set[str] = set()

    for raw_md5 in candidate_md5s:
        md5 = str(raw_md5).strip().lower()
        if not md5 or md5 in seen or not _MD5_RE.match(md5):
            continue
        seen.add(md5)

        local_path_str = asset_resolver(md5)
        if not local_path_str:
            continue
        path = Path(local_path_str)
        if not path.is_file():
            continue

        encoded_uri, byte_len = _encode_thumbnail_data_uri(path, max_px=clamped_px)
        if encoded_uri is None or byte_len <= 0:
            continue

        if total_bytes + byte_len > max_total_bytes:
            # Stop once the total byte budget would be exceeded
            continue

        embedded[md5] = encoded_uri
        total_bytes += byte_len

    return embedded, total_bytes


def _encode_thumbnail_data_uri(path: Path, *, max_px: int) -> tuple[str | None, int]:
    """Decode, resize, and encode a local image file to a compact data URI."""
    try:
        with Image.open(path) as img:
            # Handle animated GIF/WebP by taking the first frame cleanly
            img.seek(0)
            frame = img.convert("RGBA")
            frame.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)

            buf = io.BytesIO()
            mime = "image/webp"
            try:
                frame.save(buf, format="WEBP", quality=78, method=4)
            except Exception:
                buf = io.BytesIO()
                mime = "image/png"
                frame.save(buf, format="PNG", optimize=True)

            raw_bytes = buf.getvalue()
            if not raw_bytes:
                return None, 0
            b64 = base64.b64encode(raw_bytes).decode("ascii")
            return f"data:{mime};base64,{b64}", len(raw_bytes)
    except Exception:
        return None, 0
