"""Classify differences between two variants of one message (ADR-004 §2.3).

`message_fact`: some field has a value on both sides and the values differ.
`field_completion`: every difference is "missing on one side, present on the other".
`media_path`: only remote media addresses differ (they carry per-export expiring tokens).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.domain.entities import CanonicalMessage, MessageElement


class DifferenceCategory(StrEnum):
    """Four strictly separated cross-import difference categories."""

    MESSAGE_FACT = "message_fact"
    FIELD_COMPLETION = "field_completion"
    IDENTITY_OBSERVATION = "identity_observation"
    MEDIA_PATH = "media_path"


@dataclass(frozen=True)
class VariantDifference:
    """Differing field names split by whether they contradict or merely complete each other."""

    contradicting_fields: tuple[str, ...]
    completing_fields: tuple[str, ...]


def categorize(contradicting: Collection[str], completing: Collection[str]) -> DifferenceCategory:
    if contradicting:
        return DifferenceCategory.MESSAGE_FACT
    if completing:
        return DifferenceCategory.FIELD_COMPLETION
    return DifferenceCategory.MEDIA_PATH


# Derived booleans/counters follow from elements & text; reporting them would double count.
_STATE_FIELDS = ("is_recalled", "is_system")
_SCALAR_FIELDS = ("seq_raw", "ts_ms", "member_key", "raw_type")
_OPTIONAL_FIELDS = ("clean_text", "reply_to_msg_id", "at_member_keys")


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == () or value == [] or value == {}


def _elem_dict(elem: MessageElement) -> dict[str, Any]:
    data = elem.model_dump(mode="json")
    data.pop("elem_index")
    data.pop("url")  # expiring download address, not a message fact
    return data


def _is_completion(sparse: dict[str, Any], full: dict[str, Any]) -> bool:
    """True when `full` equals `sparse` except for values `sparse` leaves empty."""
    for key, value in sparse.items():
        other = full.get(key)
        if isinstance(value, dict) and isinstance(other, dict):
            if not _is_completion(value, other):
                return False
        elif not _is_empty(value) and value != other:
            return False
    return True


def _elements_complete(sparse: Sequence[MessageElement], full: Sequence[MessageElement]) -> bool:
    """True when `sparse` is a subsequence of `full` up to empty fields."""
    remaining = iter([_elem_dict(e) for e in full])
    return all(
        any(_is_completion(candidate, other) for other in remaining)
        for candidate in (_elem_dict(e) for e in sparse)
    )


def diff_variants(a: CanonicalMessage, b: CanonicalMessage) -> VariantDifference:
    """Compare two stored variants of the same message id."""
    contradicting: list[str] = []
    completing: list[str] = []

    for name in (*_STATE_FIELDS, *_SCALAR_FIELDS):
        va, vb = getattr(a, name), getattr(b, name)
        if va == vb:
            continue
        if name == "seq_raw" and (_is_empty(va) or _is_empty(vb)):
            completing.append(name)
        else:
            contradicting.append(name)

    if [_elem_dict(e) for e in a.elements] == [_elem_dict(e) for e in b.elements]:
        elements_differ, elements_completing = False, False
    else:
        elements_differ = True
        elements_completing = _elements_complete(a.elements, b.elements) or _elements_complete(
            b.elements, a.elements
        )

    for name in _OPTIONAL_FIELDS:
        va, vb = getattr(a, name), getattr(b, name)
        if va == vb:
            continue
        if _is_empty(va) or _is_empty(vb):
            completing.append(name)
        else:
            contradicting.append(name)
    if elements_differ:
        (completing if elements_completing else contradicting).append("elements")

    return VariantDifference(tuple(contradicting), tuple(completing))
