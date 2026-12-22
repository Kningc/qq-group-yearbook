"""Chunked JSONL directory reader (manifest.json + streaming orjson chunks + integrity check)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import orjson

from app.domain.entities import MalformedDiagnostic, ParsedRecord, SourceProbeResult
from app.domain.enums import SourceType
from app.domain.errors import InvalidSourceError, UnsupportedChatTypeError
from app.domain.ids import GroupId
from app.ingestion.element_parser import parse_raw_message
from app.ingestion.path_guard import resolve_under_root
from app.ingestion.time_inference import infer_export_time


def _load_manifest(root_dir: Path) -> tuple[dict[str, Any], bytes]:
    manifest_path = root_dir / "manifest.json"
    if not manifest_path.is_file():
        raise InvalidSourceError(
            "Chunked export directory must contain manifest.json",
            details={"code": "MISSING_MANIFEST"},
        )
    raw_bytes = manifest_path.read_bytes()
    try:
        data = orjson.loads(raw_bytes)
    except orjson.JSONDecodeError as exc:
        # Never echo raw parser snippets in error details (privacy boundary).
        raise InvalidSourceError(
            "Invalid JSON syntax in manifest.json",
            details={"code": "MANIFEST_JSON_SYNTAX_ERROR"},
        ) from exc
    if not isinstance(data, dict):
        raise InvalidSourceError("manifest.json root must be a JSON object")
    return data, raw_bytes


def _extract_chunks(
    manifest: dict[str, Any], root_dir: Path
) -> list[tuple[int, Path, dict[str, Any]]]:
    chunked = manifest.get("chunked")
    raw_chunks: Any = None
    if isinstance(chunked, dict) and isinstance(chunked.get("chunks"), list):
        raw_chunks = chunked["chunks"]
    elif isinstance(manifest.get("chunks"), list):
        raw_chunks = manifest["chunks"]
    else:
        raise InvalidSourceError("manifest.json missing chunked.chunks list")

    resolved: list[tuple[int, Path, dict[str, Any]]] = []
    for idx, entry in enumerate(raw_chunks):
        if not isinstance(entry, dict):
            raise InvalidSourceError(f"Chunk entry #{idx} must be a JSON object")
        rel_path = entry.get("relativePath") or entry.get("fileName")
        if not isinstance(rel_path, str) or not rel_path.strip():
            raise InvalidSourceError(f"Chunk entry #{idx} missing relativePath")
        chunk_path = resolve_under_root(root_dir, rel_path)
        if not chunk_path.is_file():
            raise InvalidSourceError(
                f"Chunk file not found: {rel_path}",
                details={"relativePath": rel_path},
            )
        chunk_index = int(entry.get("index", idx + 1))
        resolved.append((chunk_index, chunk_path, entry))
    return resolved


def validate_group_chat_info(chat_info: Any) -> tuple[str, str]:
    """Enforce strict QCE group chat gate (`chatInfo.type == 'group'` + valid `peerUid`)."""
    if not isinstance(chat_info, dict):
        raise InvalidSourceError("Missing required chatInfo object")

    raw_type = chat_info.get("type")
    if not isinstance(raw_type, str):
        raise UnsupportedChatTypeError(
            "Only QQ group chats are supported (missing or non-string chatInfo.type)",
            details={"chat_type": None},
        )
    chat_type = raw_type.strip().lower()
    if chat_type != "group":
        raise UnsupportedChatTypeError(
            f"Only QQ group chats are supported (got chatInfo.type={chat_type!r})",
            details={"chat_type": chat_type},
        )

    raw_peer = chat_info.get("peerUid")
    if raw_peer is None or isinstance(raw_peer, bool) or not isinstance(raw_peer, (str, int)):
        raise UnsupportedChatTypeError(
            "Group chat export is missing valid chatInfo.peerUid",
            details={"chat_type": chat_type},
        )
    peer_uid = str(raw_peer).strip()
    if not peer_uid:
        raise UnsupportedChatTypeError(
            "Group chat export is missing required chatInfo.peerUid",
            details={"chat_type": chat_type},
        )

    raw_name = chat_info.get("name")
    group_name = (
        raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else f"群聊({peer_uid})"
    )
    return peer_uid, group_name


def _hash_stream(hasher: hashlib._Hash, path: Path) -> None:
    with path.open("rb") as fh:
        while buf := fh.read(1024 * 1024):
            hasher.update(buf)


def probe_chunked_dir(
    root_dir: Path,
    *,
    user_confirmed_export_time_ms: int | None = None,
) -> SourceProbeResult:
    """Validate manifest, group gate, and all chunk paths without loading records."""
    manifest, raw_bytes = _load_manifest(root_dir)
    peer_uid, group_name = validate_group_chat_info(manifest.get("chatInfo"))
    chunks = _extract_chunks(manifest, root_dir)

    metadata = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else None
    export_time = infer_export_time(
        metadata,
        root_dir,
        user_confirmed_ms=user_confirmed_export_time_ms,
    )

    raw_stats = manifest.get("statistics")
    stats: dict[str, Any] = raw_stats if isinstance(raw_stats, dict) else {}
    declared_total = stats.get("totalMessages")
    declared_int = int(declared_total) if isinstance(declared_total, int) else None

    resources_dir = root_dir / "resources"
    resource_root = str(resources_dir.resolve()) if resources_dir.is_dir() else None

    # Hash manifest bytes plus full chunk file contents (streaming 1 MiB blocks) so
    # same-length content edits under the same manifest produce distinct hashes.
    hasher = hashlib.sha256(raw_bytes)
    for _, chunk_path, _ in chunks:
        hasher.update(chunk_path.name.encode("utf-8"))
        _hash_stream(hasher, chunk_path)

    return SourceProbeResult(
        source_type=SourceType.CHUNKED_JSONL,
        source_label=root_dir.name,
        peer_uid=peer_uid,
        group_name=group_name,
        manifest_hash=hasher.hexdigest(),
        export_time=export_time,
        resource_root=resource_root,
        declared_total_messages=declared_int,
        chunk_count=len(chunks),
    )


def iter_chunked_records(
    root_dir: Path,
    group_id: GroupId,
    *,
    integrity_out: list[dict[str, Any]] | None = None,
) -> Iterator[ParsedRecord | MalformedDiagnostic]:
    """Stream all chunked JSONL records line-by-line, verifying bytes/count/time boundaries."""
    manifest, _ = _load_manifest(root_dir)
    validate_group_chat_info(manifest.get("chatInfo"))
    chunks = _extract_chunks(manifest, root_dir)

    source_order = 0
    for chunk_index, chunk_path, entry in chunks:
        actual_bytes = chunk_path.stat().st_size
        declared_bytes = entry.get("bytes")
        if (
            integrity_out is not None
            and isinstance(declared_bytes, int)
            and declared_bytes != actual_bytes
        ):
            integrity_out.append(
                {
                    "chunk_index": chunk_index,
                    "field": "bytes",
                    "declared": declared_bytes,
                    "actual": actual_bytes,
                }
            )

        physical_count = 0
        min_ts: int | None = None
        max_ts: int | None = None

        with chunk_path.open("rb") as fh:
            for line_no, raw_line in enumerate(fh, start=1):
                stripped = raw_line.strip()
                if not stripped:
                    continue
                physical_count += 1
                try:
                    obj = orjson.loads(stripped)
                except orjson.JSONDecodeError:
                    yield MalformedDiagnostic(
                        chunk_index=chunk_index,
                        line_no=line_no,
                        reason="Invalid JSON syntax on line",
                        code="JSON_DECODE_ERROR",
                    )
                    continue
                if not isinstance(obj, dict):
                    yield MalformedDiagnostic(
                        chunk_index=chunk_index,
                        line_no=line_no,
                        reason="JSONL line is not a JSON object",
                        code="NOT_OBJECT",
                    )
                    continue
                try:
                    source_order += 1
                    rec = parse_raw_message(
                        obj,
                        group_id,
                        chunk_index=chunk_index,
                        line_no=line_no,
                        source_order=source_order,
                    )
                except ValueError as exc:
                    yield MalformedDiagnostic(
                        chunk_index=chunk_index,
                        line_no=line_no,
                        reason=str(exc),
                        code="INVALID_MESSAGE_SCHEMA",
                    )
                    continue

                ts = rec.message.ts_ms
                min_ts = ts if min_ts is None else min(min_ts, ts)
                max_ts = ts if max_ts is None else max(max_ts, ts)
                yield rec

        if integrity_out is not None:
            declared_count = entry.get("count")
            if isinstance(declared_count, int) and declared_count != physical_count:
                integrity_out.append(
                    {
                        "chunk_index": chunk_index,
                        "field": "count",
                        "declared": declared_count,
                        "actual": physical_count,
                    }
                )
            declared_start = entry.get("startTsMs")
            if min_ts is not None and isinstance(declared_start, int) and declared_start != min_ts:
                integrity_out.append(
                    {
                        "chunk_index": chunk_index,
                        "field": "startTsMs",
                        "declared": declared_start,
                        "actual": min_ts,
                    }
                )
            declared_end = entry.get("endTsMs")
            if max_ts is not None and isinstance(declared_end, int) and declared_end != max_ts:
                integrity_out.append(
                    {
                        "chunk_index": chunk_index,
                        "field": "endTsMs",
                        "declared": declared_end,
                        "actual": max_ts,
                    }
                )
