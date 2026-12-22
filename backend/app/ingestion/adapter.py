"""Unified QceSourceAdapter facade supporting chunked JSONL directories and single JSON files."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from app.domain.entities import MalformedDiagnostic, ParsedRecord, SourceProbeResult
from app.domain.errors import InvalidSourceError
from app.domain.ids import GroupId
from app.ingestion.chunked_jsonl import iter_chunked_records, probe_chunked_dir
from app.ingestion.path_guard import validate_allowed_root
from app.ingestion.single_json import iter_single_json_records, probe_single_json


class QceSourceAdapter:
    """Unified adapter for qq-chat-exporter group chat JSON exports."""

    def __init__(self, allowed_roots: Sequence[Path] | None = None) -> None:
        self._allowed_roots = tuple(allowed_roots) if allowed_roots else None

    def _resolve_source(self, source_path: str) -> Path:
        path = Path(source_path)
        if not path.exists():
            raise InvalidSourceError(
                f"Import source does not exist: {source_path}",
                details={"path": source_path},
            )
        return validate_allowed_root(path, self._allowed_roots)

    def probe(
        self,
        source_path: str,
        *,
        user_confirmed_export_time_ms: int | None = None,
    ) -> SourceProbeResult:
        """Probe source container type, enforce group gate, and infer export time."""
        resolved = self._resolve_source(source_path)
        if resolved.is_dir():
            return probe_chunked_dir(
                resolved,
                user_confirmed_export_time_ms=user_confirmed_export_time_ms,
            )

        suffix = resolved.suffix.lower()
        if suffix == ".json":
            return probe_single_json(
                resolved,
                user_confirmed_export_time_ms=user_confirmed_export_time_ms,
            )

        raise InvalidSourceError(
            f"Unsupported import file format '{suffix}'. Only QCE chunked directories "
            "with manifest.json or single-file .json exports are accepted.",
            details={"path": str(resolved), "suffix": suffix},
        )

    def iter_records(
        self,
        source_path: str,
        group_id: GroupId,
        *,
        integrity_out: list[dict[str, Any]] | None = None,
    ) -> Iterator[ParsedRecord | MalformedDiagnostic]:
        """Stream normalized, remark-stripped records from chunked or single-file QCE source."""
        resolved = self._resolve_source(source_path)
        if resolved.is_dir():
            yield from iter_chunked_records(resolved, group_id, integrity_out=integrity_out)
            return

        if resolved.suffix.lower() == ".json":
            yield from iter_single_json_records(resolved, group_id)
            return

        raise InvalidSourceError(
            f"Unsupported import source: {source_path}",
            details={"path": str(resolved)},
        )
