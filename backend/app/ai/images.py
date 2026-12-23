"""Prepares pictures for recognition: small, re-encoded, and without metadata."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError

MAX_IMAGE_PX = 512
IMAGES_PER_REQUEST = 6
MAX_IMAGES_PER_RUN = 60
MAX_SOURCE_PIXELS = 60_000_000


@dataclass(frozen=True)
class PreparedImage:
    md5: str
    data: bytes
    asset_hash: str


def prepare_image(md5: str, raw: bytes) -> PreparedImage | None:
    """First frame, at most 512 px, re-encoded as JPEG so no metadata survives."""
    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.width * img.height > MAX_SOURCE_PIXELS:
                return None
            img.seek(0)
            frame = img.convert("RGBA")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, EOFError):
        return None
    frame.thumbnail((MAX_IMAGE_PX, MAX_IMAGE_PX))
    canvas = Image.new("RGB", frame.size, "white")
    canvas.paste(frame, mask=frame.getchannel("A"))
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=80)
    data = buf.getvalue()
    return PreparedImage(md5, data, hashlib.sha256(data).hexdigest())
