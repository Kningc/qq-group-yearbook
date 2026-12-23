"""The one rule for the time window of a dataset, however it is set."""

from __future__ import annotations

from app.domain.errors import InvalidPeriodError


def require_window(start_ts_ms: int | None, end_ts_ms: int | None) -> None:
    if start_ts_ms is not None and end_ts_ms is not None and start_ts_ms > end_ts_ms:
        raise InvalidPeriodError("数据集开始时间不能晚于结束时间")
