"""Text/Markdown priority cleaning, URL extraction, and Unicode grapheme (\\X) emoji helpers."""

from __future__ import annotations

import re

import regex

from app.domain.entities import MessageElement
from app.domain.enums import ElementType

# Control characters excluding \n (0x0A), \t (0x09), and Unicode ZWJ/ZWNJ (\u200c/\u200d)
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\ufeff]")
_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+")
_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_CODE_FENCE_RE = re.compile(r"```[a-zA-Z0-9_-]*\n?|```")
_MD_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
_MD_HEADING_RE = re.compile(r"(?m)^\s{0,3}#{1,6}\s+")
_MD_QUOTE_RE = re.compile(r"(?m)^\s{0,3}>\s?")
_MD_LIST_RE = re.compile(r"(?m)^\s{0,3}(?:[-*+]|\d+\.)\s+")
_MD_EMPHASIS_RE = re.compile(r"(\*\*|__|\*|_|~~)")
_MD_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")

_GRAPHEME_RE = regex.compile(r"\X")
_EMOJI_CLUSTER_RE = regex.compile(
    r"(?:\p{Extended_Pictographic}|[\u2600-\u27BF]|[#*0-9]\ufe0f?\u20e3|[\U0001F1E6-\U0001F1FF]{2})"
)


def clean_plain_text(raw: str) -> str:
    """Normalize control chars and trim outer whitespace while preserving inner newlines."""
    if not raw:
        return ""
    cleaned = raw.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CTRL_RE.sub("", cleaned)
    return cleaned.strip()


def clean_markdown_text(raw: str) -> str:
    """Strip Markdown syntax markers and link targets to obtain clean plain text."""
    if not raw:
        return ""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = _MD_CODE_FENCE_RE.sub("", text)
    text = _MD_IMAGE_RE.sub(r"\1", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _MD_INLINE_CODE_RE.sub(r"\1", text)
    text = _MD_HEADING_RE.sub("", text)
    text = _MD_QUOTE_RE.sub("", text)
    text = _MD_LIST_RE.sub("", text)
    text = _MD_EMPHASIS_RE.sub("", text)
    text = _MD_HTML_TAG_RE.sub("", text)
    return clean_plain_text(text)


def extract_urls(text: str) -> tuple[str, ...]:
    """Extract unique HTTP(S) URLs preserving order."""
    if not text:
        return ()
    seen: list[str] = []
    for match in _URL_RE.findall(text):
        cleaned = match.rstrip(".,;:!?，。；：！？")
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return tuple(seen)


def extract_emojis(text: str) -> tuple[str, ...]:
    """Extract Unicode Emoji using full grapheme clusters (\\X)."""
    if not text:
        return ()
    result: list[str] = []
    for cluster in _GRAPHEME_RE.findall(text):
        if _EMOJI_CLUSTER_RE.search(cluster):
            result.append(cluster)
    return tuple(result)


def extract_structured_at_names(
    raw_elements: list[object],
    raw_mentions: list[object],
) -> list[str]:
    """Extract normalized non-@all raw mention names transiently for duplicate label stripping."""
    names: set[str] = set()
    for raw_item in raw_elements:
        if not isinstance(raw_item, dict) or raw_item.get("type") != "at":
            continue
        data = raw_item.get("data")
        if not isinstance(data, dict):
            continue
        at_type = data.get("atType")
        uid = str(data.get("uid") or "").strip().lower()
        if at_type == 1 or uid in {"all", "0"}:
            continue
        nm = _CTRL_RE.sub("", str(data.get("name") or "")).strip().lstrip("@").strip()
        if nm:
            names.add(nm)
    for raw_mn in raw_mentions:
        if not isinstance(raw_mn, dict):
            continue
        m_type = str(raw_mn.get("type") or "").strip().lower()
        uid = str(raw_mn.get("uid") or "").strip().lower()
        if m_type == "all" or uid in {"all", "0"}:
            continue
        nm = _CTRL_RE.sub("", str(raw_mn.get("name") or "")).strip().lstrip("@").strip()
        if nm:
            names.add(nm)
    return sorted(names, key=len, reverse=True)


def strip_duplicate_at_labels(text: str, structured_names: list[str]) -> str:
    """Remove standalone `@<raw_name>` mention labels matching structured targets.

    Normalizes control/zero-width chars before matching, and preserves emails
    (e.g. `team@example.com`) and longer identifiers while still stripping labels
    followed by sentence punctuation (e.g. `@Name. ` or `@Name。`).
    """
    if not text or not structured_names:
        return text
    out = _CTRL_RE.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    for raw_name in structured_names:
        norm_name = _CTRL_RE.sub("", raw_name).lstrip("@").strip()
        if not norm_name:
            continue
        escaped = re.escape(norm_name)
        right_boundary = (
            r"(?![A-Za-z0-9_-]|\.[A-Za-z0-9])"
            if norm_name[-1].isascii() and (norm_name[-1].isalnum() or norm_name[-1] == "_")
            else ""
        )
        pattern = re.compile(rf"(?<![A-Za-z0-9._%+-])@{escaped}{right_boundary}[ \u00a0]?")
        out = pattern.sub("", out)
    return out


def strip_at_labels_across_text_runs(
    parsed_elements: list[MessageElement],
    raw_elements: list[object],
    structured_names: list[str],
) -> list[str]:
    """Strip duplicate `@<raw_name>` labels across contiguous `TEXT` element runs in-place.

    Returns the updated raw `text_parts` list for downstream `clean_text` assembly.
    """
    raw_text_by_idx: dict[int, str] = {}
    for idx, item in enumerate(raw_elements):
        if isinstance(item, dict) and item.get("type") == "text":
            data = item.get("data")
            t_val = data.get("text") if isinstance(data, dict) else None
            raw_text_by_idx[idx] = str(t_val) if isinstance(t_val, str) else ""

    rebuilt_parts: list[str] = []
    i = 0
    n_el = len(parsed_elements)
    while i < n_el:
        if parsed_elements[i].elem_type != ElementType.TEXT:
            i += 1
            continue
        j = i
        while j < n_el and parsed_elements[j].elem_type == ElementType.TEXT:
            j += 1
        raw_run = "".join(
            raw_text_by_idx.get(parsed_elements[k].elem_index, "") for k in range(i, j)
        )
        norm_run = _CTRL_RE.sub("", raw_run.replace("\r\n", "\n").replace("\r", "\n"))
        stripped_run = strip_duplicate_at_labels(norm_run, structured_names)
        if stripped_run != norm_run:
            cleaned_run = clean_plain_text(stripped_run)
            parsed_elements[i] = parsed_elements[i].model_copy(update={"text": cleaned_run})
            for k in range(i + 1, j):
                parsed_elements[k] = parsed_elements[k].model_copy(update={"text": ""})
        if stripped_run:
            rebuilt_parts.append(stripped_run)
        i = j
    return rebuilt_parts
