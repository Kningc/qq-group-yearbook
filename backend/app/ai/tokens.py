"""Conservative token estimate used for previews and budget checks."""

from __future__ import annotations

import json
import math
from typing import Any

IMAGE_TOKENS = 900  # upper bound for one ≤512 px image on common vision models


def estimate_tokens(text: str) -> int:
    """One token per CJK character, one per three other characters, rounded up."""
    wide = sum(1 for ch in text if ord(ch) > 0x2E7F)
    return wide + math.ceil((len(text) - wide) / 3)


def estimate_request_tokens(body: dict[str, Any], images: int = 0) -> int:
    messages = json.dumps(body.get("messages", []), ensure_ascii=False)
    return estimate_tokens(messages) + images * IMAGE_TOKENS
