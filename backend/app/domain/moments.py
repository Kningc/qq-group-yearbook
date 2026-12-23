"""One address for a busy moment and a highlight that are the same conversation."""

from __future__ import annotations

import re

_MOMENT_RE = re.compile(r"(?:(?:evt|hl)_)?(\d+)_(\d+)(?:_.+)?")


def moment_span(moment_id: str) -> tuple[int, int] | None:
    """First and last timestamp, which every moment id is made of."""
    match = _MOMENT_RE.fullmatch(moment_id)
    return (int(match.group(1)), int(match.group(2))) if match else None


def moment_target(moment_id: str) -> str:
    span = moment_span(moment_id)
    return f"{span[0]}_{span[1]}" if span else moment_id
