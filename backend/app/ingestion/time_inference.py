"""Export timestamp provenance and five-level trust tier inference."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.domain.entities import ExportTimeInfo
from app.domain.enums import ExportTimeSource, TimeConfidence

# Matches QCE directory/file timestamp suffixes like _20261221_180848465 or _20261221_180848
_DIR_TS_RE = re.compile(r"(?<!\d)(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})(\d{3})?(?!\d)")

_DECLARED_METADATA_KEYS = (
    "exportTimeMs",
    "export_time_ms",
    "exportTime",
    "exportedAt",
    "exported_at",
    "generatedAt",
    "createdAt",
)

_DEFAULT_TZ = timezone(timedelta(hours=8))


def _parse_declared_timestamp(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = int(raw)
        if val <= 0:
            return None
        # Heuristic: values < 10^11 are seconds, convert to ms.
        return val * 1000 if val < 100_000_000_000 else val
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if text.isdigit():
            val = int(text)
            return val * 1000 if val < 100_000_000_000 else val
        try:
            iso = text.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_DEFAULT_TZ)
            return int(dt.timestamp() * 1000)
        except ValueError:
            return None
    return None


def _parse_name_timestamp(name: str) -> int | None:
    match = _DIR_TS_RE.search(name)
    if not match:
        return None
    year, month, day, hour, minute, second, ms_str = match.groups()
    try:
        dt = datetime(
            int(year),
            int(month),
            int(day),
            int(hour),
            int(minute),
            int(second),
            int(ms_str) * 1000 if ms_str else 0,
            tzinfo=_DEFAULT_TZ,
        )
    except ValueError:
        return None
    return int(dt.timestamp() * 1000)


def infer_export_time(
    metadata: dict[str, Any] | None,
    source_path: Path,
    *,
    user_confirmed_ms: int | None = None,
    use_file_mtime_fallback: bool = True,
) -> ExportTimeInfo:
    """Infer export timestamp with explicit provenance and confidence tier.

    Never fabricates export time from message `timeRange.start/end`.
    """
    if user_confirmed_ms is not None:
        return ExportTimeInfo(
            export_time_ms=user_confirmed_ms,
            source=ExportTimeSource.USER_CONFIRMED,
            confidence=TimeConfidence.HIGH,
        )

    if isinstance(metadata, dict):
        for key in _DECLARED_METADATA_KEYS:
            if key in metadata:
                parsed = _parse_declared_timestamp(metadata[key])
                if parsed is not None:
                    return ExportTimeInfo(
                        export_time_ms=parsed,
                        source=ExportTimeSource.DECLARED_IN_FILE,
                        confidence=TimeConfidence.HIGH,
                    )

    from_name = _parse_name_timestamp(source_path.name)
    if from_name is not None:
        return ExportTimeInfo(
            export_time_ms=from_name,
            source=ExportTimeSource.PARSED_FROM_DIR_NAME,
            confidence=TimeConfidence.INFERRED,
        )

    if use_file_mtime_fallback and source_path.exists():
        try:
            mtime_ms = int(source_path.stat().st_mtime * 1000)
            return ExportTimeInfo(
                export_time_ms=mtime_ms,
                source=ExportTimeSource.FILE_MTIME,
                confidence=TimeConfidence.LOW,
            )
        except OSError:
            pass

    return ExportTimeInfo(
        export_time_ms=None,
        source=ExportTimeSource.UNKNOWN,
        confidence=TimeConfidence.UNKNOWN,
    )
