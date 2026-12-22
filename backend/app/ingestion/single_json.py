"""Streaming single-file QCE JSON reader using ijson (O(1) RAM header & record streaming)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import ijson
from ijson.common import ObjectBuilder

from app.domain.entities import MalformedDiagnostic, ParsedRecord, SourceProbeResult
from app.domain.enums import SourceType
from app.domain.errors import InvalidSourceError
from app.domain.ids import GroupId
from app.ingestion.chunked_jsonl import validate_group_chat_info
from app.ingestion.element_parser import parse_raw_message
from app.ingestion.time_inference import infer_export_time

_HEADER_KEYS = frozenset({"metadata", "chatInfo", "statistics"})


def _read_single_json_header(
    json_path: Path,
    *,
    validate_full_syntax: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Stream-parse metadata, chatInfo, and statistics without ever loading `messages` into RAM.

    When `validate_full_syntax=True`, streams all tokens in O(1) memory via yajl2_c so syntax
    errors inside `messages` are rejected during probe without echoing raw bytes.
    """
    headers: dict[str, Any] = {}
    active_key: str | None = None
    builder: ObjectBuilder | None = None
    depth = 0
    seen_root_map = False

    try:
        with json_path.open("rb") as fh:
            for prefix, event, value in ijson.parse(fh, use_float=True):
                if not seen_root_map:
                    if event != "start_map":
                        raise InvalidSourceError(
                            "Single-file JSON root must be an object",
                            details={"code": "INVALID_JSON_ROOT"},
                        )
                    seen_root_map = True
                    continue

                if active_key is not None and builder is not None:
                    builder.event(event, value)
                    if event in ("start_map", "start_array"):
                        depth += 1
                    elif event in ("end_map", "end_array"):
                        depth -= 1
                        if depth == 0:
                            headers[active_key] = builder.value
                            active_key = None
                            builder = None
                    continue

                # Top-level key transition
                if prefix == "" and event == "map_key":
                    key = str(value)
                    if key in _HEADER_KEYS:
                        active_key = key
                        builder = ObjectBuilder()
                        depth = 0
                    elif key == "messages" and "chatInfo" in headers and not validate_full_syntax:
                        break
    except InvalidSourceError:
        raise
    except Exception as exc:
        # Privacy boundary: return safe error code only — never echo raw JSON snippets!
        raise InvalidSourceError(
            "Malformed JSON syntax in single-file export",
            details={"code": "SINGLE_JSON_SYNTAX_ERROR"},
        ) from exc

    raw_meta = headers.get("metadata")
    raw_chat = headers.get("chatInfo")
    raw_stats = headers.get("statistics")
    metadata: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    chat_info: dict[str, Any] = raw_chat if isinstance(raw_chat, dict) else {}
    statistics: dict[str, Any] = raw_stats if isinstance(raw_stats, dict) else {}
    return metadata, chat_info, statistics


def _hash_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            hasher.update(chunk)
    return hasher.hexdigest()


def probe_single_json(
    json_path: Path,
    *,
    user_confirmed_export_time_ms: int | None = None,
) -> SourceProbeResult:
    """Validate single-file QCE JSON header and group gate via O(1)-memory streaming parser."""
    metadata, chat_info, statistics = _read_single_json_header(json_path)
    peer_uid, group_name = validate_group_chat_info(chat_info)

    export_time = infer_export_time(
        metadata,
        json_path,
        user_confirmed_ms=user_confirmed_export_time_ms,
    )
    declared_total = statistics.get("totalMessages")
    declared_int = int(declared_total) if isinstance(declared_total, int) else None

    resources_dir = json_path.parent / "resources"
    resource_root = str(resources_dir.resolve()) if resources_dir.is_dir() else None

    return SourceProbeResult(
        source_type=SourceType.SINGLE_JSON,
        source_label=json_path.name,
        peer_uid=peer_uid,
        group_name=group_name,
        manifest_hash=_hash_file(json_path),
        export_time=export_time,
        resource_root=resource_root,
        declared_total_messages=declared_int,
        chunk_count=1,
    )


def iter_single_json_records(
    json_path: Path,
    group_id: GroupId,
) -> Iterator[ParsedRecord | MalformedDiagnostic]:
    """Stream `messages.item` from a single-file QCE JSON with bounded memory."""
    _, chat_info, _ = _read_single_json_header(json_path, validate_full_syntax=False)
    validate_group_chat_info(chat_info)

    source_order = 0
    try:
        with json_path.open("rb") as fh:
            for idx, item in enumerate(ijson.items(fh, "messages.item", use_float=True), start=1):
                if not isinstance(item, dict):
                    yield MalformedDiagnostic(
                        chunk_index=1,
                        line_no=idx,
                        reason="Message entry is not a JSON object",
                        code="NOT_OBJECT",
                    )
                    continue
                try:
                    source_order += 1
                    yield parse_raw_message(
                        item,
                        group_id,
                        chunk_index=1,
                        line_no=idx,
                        source_order=source_order,
                    )
                except ValueError as exc:
                    yield MalformedDiagnostic(
                        chunk_index=1,
                        line_no=idx,
                        reason=str(exc),
                        code="INVALID_MESSAGE_SCHEMA",
                    )
    except Exception as exc:
        raise InvalidSourceError(
            "Malformed JSON syntax while streaming messages array",
            details={"code": "SINGLE_JSON_STREAM_ERROR"},
        ) from exc
