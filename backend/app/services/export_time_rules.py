"""Rules every user-supplied export time must satisfy, at import and afterwards (ADR-004 §3.2)."""

from __future__ import annotations

from typing import Any

from app.domain.entities import ExportTimeInfo
from app.domain.enums import ExportTimeSource, TimeConfidence
from app.domain.errors import ExportTimeLockedError, InvalidExportTimeError

_FUTURE_TOLERANCE_MS = 86_400_000


def require_override(source: ExportTimeSource, *, override_declared: bool) -> None:
    """A time declared by the export file may only be replaced on explicit request."""
    if source == ExportTimeSource.DECLARED_IN_FILE and not override_declared:
        raise ExportTimeLockedError("该时间由导出文件声明，如需修正请明确选择覆盖")


def require_not_future(export_time_ms: int, now_ms: int) -> None:
    if export_time_ms > now_ms + _FUTURE_TOLERANCE_MS:
        raise InvalidExportTimeError("导出时间不能晚于当前时间")


def require_after_last_message(export_time_ms: int, last_message_ts_ms: int | None) -> None:
    if last_message_ts_ms is not None and export_time_ms < last_message_ts_ms:
        raise InvalidExportTimeError(
            "导出时间不能早于该导入的最后一条消息",
            details={"last_message_ts_ms": last_message_ts_ms},
        )


def import_priority_key(export_time: ExportTimeInfo, imported_at_ms: int) -> tuple[int, int, int]:
    """In-memory equivalent of `PRIORITY_ORDER_SQL` for the import being written (ADR-004 §2.1)."""
    trusted_ms = (
        export_time.export_time_ms if export_time.confidence == TimeConfidence.HIGH else None
    )
    return (
        int(export_time.confidence == TimeConfidence.HIGH),
        trusted_ms if trusted_ms is not None else -1,
        imported_at_ms,
    )


def export_time_fields(
    inferred: ExportTimeInfo, confirmed: ExportTimeInfo | None, now_ms: int
) -> dict[str, Any]:
    """`ImportRecord` time columns; a confirmed time keeps the inferred one for later revert."""
    used = confirmed or inferred
    fields: dict[str, Any] = {
        "export_time_ms": used.export_time_ms,
        "export_time_source": used.source,
        "export_time_confidence": used.confidence,
    }
    if confirmed is not None:
        fields |= {
            "original_export_time_ms": inferred.export_time_ms,
            "original_export_time_source": inferred.source,
            "original_export_time_confidence": inferred.confidence,
            "export_time_confirmed_at_ms": now_ms,
        }
    return fields


def confirm_at_import(
    inferred: ExportTimeInfo, user_ms: int | None, *, override_declared: bool, now_ms: int
) -> ExportTimeInfo | None:
    """Return the user-confirmed time to store, or None to keep the inferred one."""
    if user_ms is None or (
        inferred.source == ExportTimeSource.DECLARED_IN_FILE and inferred.export_time_ms == user_ms
    ):
        return None
    require_override(inferred.source, override_declared=override_declared)
    require_not_future(user_ms, now_ms)
    return ExportTimeInfo(
        export_time_ms=user_ms,
        source=ExportTimeSource.USER_CONFIRMED,
        confidence=TimeConfidence.HIGH,
    )
