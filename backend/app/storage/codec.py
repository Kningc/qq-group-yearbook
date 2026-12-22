"""Zstd compression codecs for canonical messages and snapshot payloads."""

from __future__ import annotations

import threading
from typing import Any

import orjson
import zstandard as zstd

from app.domain.entities import CanonicalMessage


class _ZstdContexts(threading.local):
    """One compressor/decompressor pair per thread.

    zstandard contexts are not thread-safe: sharing one across request threads corrupts output or
    crashes the interpreter, so no other module may create or hold its own context.
    """

    def __init__(self) -> None:
        self.compressor = zstd.ZstdCompressor(level=3)
        self.decompressor = zstd.ZstdDecompressor()


_ZSTD = _ZstdContexts()


def compress_bytes(raw: bytes) -> bytes:
    """Compress with the calling thread's own Zstd context."""
    return bytes(_ZSTD.compressor.compress(raw))


def decompress_bytes(blob: bytes) -> bytes:
    """Decompress with the calling thread's own Zstd context."""
    return bytes(_ZSTD.decompressor.decompress(blob))


def compress_json(payload: Any) -> bytes:
    """Serialize any JSON-compatible value with orjson and compress via Zstd."""
    return compress_bytes(orjson.dumps(payload))


def decompress_json(blob: bytes) -> Any:
    """Decompress Zstd blob and parse via orjson."""
    return orjson.loads(decompress_bytes(blob))


def compress_message(message: CanonicalMessage) -> bytes:
    """Serialize and Zstd-compress a CanonicalMessage."""
    return compress_json(message.model_dump(mode="json"))


def decompress_message(blob: bytes) -> CanonicalMessage:
    """Decompress Zstd blob and validate directly via Rust pydantic_core JSON parser."""
    return CanonicalMessage.model_validate_json(decompress_bytes(blob))
