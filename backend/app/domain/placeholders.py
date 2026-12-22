"""Persistent `{{member:...}}` / `{{stat:...}}` placeholder grammar shared by all layers."""

from __future__ import annotations

import re

MEMBER_PLACEHOLDER_RE = re.compile(r"\{\{\s*member\s*:\s*([^{}\s]+)\s*\}\}")
STAT_PLACEHOLDER_RE = re.compile(r"\{\{\s*stat\s*:\s*([^{}\s]+)\s*\}\}")
ANY_PLACEHOLDER_RE = re.compile(r"\{\{.*?\}\}", re.DOTALL)


def member_token(member_key: str) -> str:
    return f"{{{{member:{member_key}}}}}"


def stat_token(stat_key: str) -> str:
    return f"{{{{stat:{stat_key}}}}}"


def strip_placeholders(text: str) -> str:
    """Remove every placeholder so the remaining characters can be checked on their own."""
    return ANY_PLACEHOLDER_RE.sub("", text)
