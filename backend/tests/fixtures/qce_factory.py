"""Synthetic qq-chat-exporter JSON / chunked JSONL fixture builder."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def make_sender(
    uid: str,
    *,
    uin: str | None = None,
    group_card: str | None = None,
    nickname: str | None = None,
    name: str | None = None,
    remark: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    sender: dict[str, Any] = {
        "uid": uid,
        "uin": uin or uid.replace("u_", ""),
        "name": name or remark or group_card or nickname or uid,
    }
    if group_card is not None:
        sender["groupCard"] = group_card
    if nickname is not None:
        sender["nickname"] = nickname
    if remark is not None:
        sender["remark"] = remark
    if title is not None:
        sender["title"] = title
    return sender


def make_message(
    msg_id: str,
    *,
    seq: str,
    ts_ms: int,
    sender: dict[str, Any],
    elements: list[dict[str, Any]],
    raw_type: str = "text",
    system: bool = False,
    recalled: bool = False,
    mentions: list[dict[str, Any]] | None = None,
    resources: list[dict[str, Any]] | None = None,
    fallback_text: str | None = None,
) -> dict[str, Any]:
    return {
        "id": msg_id,
        "seq": seq,
        "timestamp": ts_ms,
        "time": "2026-10-01T12:00:00.000Z",
        "type": raw_type,
        "system": system,
        "recalled": recalled,
        "sender": sender,
        "content": {
            "text": fallback_text or "",
            "html": "",
            "elements": elements,
            "mentions": mentions or [],
            "resources": resources or [],
        },
    }


def make_chat_info(
    *,
    peer_uid: str = "900001001",
    name: str = "合成测试群",
    chat_type: str = "group",
) -> dict[str, Any]:
    return {
        "name": name,
        "type": chat_type,
        "selfUid": "u_self",
        "selfUin": "10000",
        "selfName": "测试账号",
        "peerUid": peer_uid,
        "avatar": "",
    }


def make_metadata(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "name": "QQChatExporter",
        "version": "0.1.0",
        "copyright": "synthetic-fixture",
    }
    if extra:
        meta.update(extra)
    return meta


def write_chunked_export(
    root_dir: Path,
    messages: list[dict[str, Any]],
    *,
    chat_info: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    chunk_count: int = 3,
    malformed_lines: dict[int, list[str]] | None = None,
    override_chunk_entries: list[dict[str, Any]] | None = None,
    resources: dict[str, bytes] | None = None,
) -> Path:
    """Write a complete synthetic QCE chunked JSONL directory."""
    root_dir.mkdir(parents=True, exist_ok=True)
    chunks_dir = root_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    # Split messages deterministically across `chunk_count` chunks.
    buckets: list[list[dict[str, Any]]] = [[] for _ in range(max(1, chunk_count))]
    for idx, msg in enumerate(messages):
        bucket_idx = min(len(buckets) - 1, (idx * len(buckets)) // max(1, len(messages)))
        buckets[bucket_idx].append(msg)

    chunk_entries: list[dict[str, Any]] = []
    for c_idx, bucket in enumerate(buckets, start=1):
        fname = f"c{c_idx:06d}.jsonl"
        rel = f"chunks/{fname}"
        fpath = root_dir / rel
        lines = [json.dumps(m, ensure_ascii=False) for m in bucket]
        if malformed_lines and c_idx in malformed_lines:
            lines.extend(malformed_lines[c_idx])
        payload = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
        fpath.write_bytes(payload)

        ts_vals = [int(m["timestamp"]) for m in bucket] if bucket else [0]
        chunk_entries.append(
            {
                "index": c_idx,
                "fileName": fname,
                "relativePath": rel,
                "start": "",
                "end": "",
                "count": len(lines),
                "bytes": len(payload),
                "startTsMs": min(ts_vals),
                "endTsMs": max(ts_vals),
            }
        )

    if override_chunk_entries is not None:
        chunk_entries = override_chunk_entries

    manifest = {
        "metadata": metadata if metadata is not None else make_metadata(),
        "chatInfo": chat_info if chat_info is not None else make_chat_info(),
        "statistics": {
            "totalMessages": len(messages),
            "timeRange": {"start": "", "end": "", "durationDays": 1},
        },
        "chunked": {
            "format": "jsonl",
            "chunksDir": "chunks",
            "chunkFileExt": ".jsonl",
            "maxMessagesPerChunk": 10000,
            "maxBytesPerChunk": 10485760,
            "chunks": chunk_entries,
        },
    }
    (root_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if resources:
        res_root = root_dir / "resources"
        for rel_path, content in resources.items():
            target = res_root / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)

    return root_dir


def write_single_json_export(
    json_path: Path,
    messages: list[dict[str, Any]],
    *,
    chat_info: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    resources: dict[str, bytes] | None = None,
) -> Path:
    """Write a complete synthetic QCE single-file JSON export."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "metadata": metadata if metadata is not None else make_metadata(),
        "chatInfo": chat_info if chat_info is not None else make_chat_info(),
        "statistics": {
            "totalMessages": len(messages),
            "timeRange": {"start": "", "end": "", "durationDays": 1},
        },
        "messages": messages,
    }
    json_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    if resources:
        res_root = json_path.parent / "resources"
        for rel_path, content in resources.items():
            target = res_root / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)

    return json_path
