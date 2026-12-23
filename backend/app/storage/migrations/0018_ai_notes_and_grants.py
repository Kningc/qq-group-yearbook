"""0018_ai_notes_and_grants.py

AI text now belongs to the thing it describes: `ai_notes` holds one row per event, pair, member,
and so on, and `ai_grants` the user's permission for a group. Readings of the old drafts that
describe one pair, one member, or one meme move to their page. The drafts themselves stay.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import orjson

from app.domain.placeholders import STAT_PLACEHOLDER_RE
from app.storage.codec import decompress_json

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS ai_grants (
        group_id TEXT PRIMARY KEY REFERENCES groups(group_id) ON DELETE CASCADE,
        grant_json TEXT NOT NULL,
        created_at_ms INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ai_notes (
        group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        target_id TEXT NOT NULL,
        import_ids_json TEXT NOT NULL,
        note_json TEXT NOT NULL,
        updated_at_ms INTEGER NOT NULL,
        PRIMARY KEY(group_id, kind, target_id)
    )
    """,
)


def _publishable(section: dict[str, Any]) -> bool:
    return section.get("status") == "passed" and section.get("review") != "rejected"


def _notes(artifact: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """`(kind, target, version)` of everything that has a page of its own now."""
    sections = [s for s in artifact.get("sections") or [] if _publishable(s)]
    options = (artifact.get("scope") or {}).get("options") or {}
    out: list[tuple[str, str, dict[str, Any]]] = []
    if artifact.get("mode") == "ondemand" and options.get("target") == "pair" and sections:
        pair = "|".join(sorted((str(options["member_a"]), str(options["member_b"]))))
        text = "\n\n".join(s["text"] for s in sections)
        quotes = [q for s in sections for q in s.get("quotes") or []][:4]
        out.append(("pair", pair, {"text": text, "quotes": quotes}))
    if artifact.get("mode") == "mapreduce":
        awards = {
            s.get("subject_member_key"): f"{s['title']}：{s['text']}"
            for s in sections
            if s.get("kind") == "award"
        }
        for s in sections:
            owner = s.get("subject_member_key")
            if s.get("kind") == "role" and owner:
                version = {"title": s["title"], "text": s["text"], "quip": awards.get(owner, "")}
                out.append(("member", str(owner), version))
            elif s.get("kind") == "meme" and "{{" not in s["title"]:
                out.append(("term", str(s["title"]), {"text": s["text"]}))
    values = {k: str(v.get("text", "")) for k, v in (artifact.get("stats") or {}).items()}
    for _kind, _target, version in out:
        for name in ("title", "text", "quip"):
            version[name] = STAT_PLACEHOLDER_RE.sub(
                lambda m: values.get(m.group(1), ""), version.get(name, "")
            )
    return out


def upgrade(conn: sqlite3.Connection) -> None:
    for statement in _SCHEMA:
        conn.execute(statement)
    rows = conn.execute(
        """
        SELECT a.artifact_zstd, a.group_id, a.created_at_ms FROM ai_artifacts a
        WHERE a.version = (
            SELECT MAX(v.version) FROM ai_artifacts v WHERE v.lineage_id = a.lineage_id
        )
        ORDER BY a.created_at_ms DESC
        """
    ).fetchall()
    for row in rows:
        artifact = decompress_json(bytes(row["artifact_zstd"]))
        scope = artifact.get("scope") or {}
        imports = [str(i) for i in scope.get("import_ids") or []]
        for kind, target, version in _notes(artifact):
            note = {
                "group_id": str(row["group_id"]),
                "kind": kind,
                "target_id": target,
                "current": version,
                "import_ids": imports,
                "window": [scope.get("start_ts_ms"), scope.get("end_ts_ms")],
                "read_messages": int((artifact.get("coverage") or {}).get("read_messages") or 0),
                "updated_at_ms": int(row["created_at_ms"]),
            }
            conn.execute(
                "INSERT OR IGNORE INTO ai_notes VALUES (?, ?, ?, ?, ?, ?)",
                (
                    note["group_id"],
                    kind,
                    target,
                    orjson.dumps(imports).decode(),
                    orjson.dumps(note).decode(),
                    note["updated_at_ms"],
                ),
            )
