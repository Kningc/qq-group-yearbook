"""Mutually exclusive message composition classifier shared by L1 metrics and comparisons."""

from __future__ import annotations

from app.domain.entities import CanonicalMessage
from app.domain.enums import ElementType

_AV_FILE = {ElementType.VIDEO, ElementType.AUDIO, ElementType.FILE}
_EMOTE = {ElementType.FACE, ElementType.MARKET_FACE}


def classify_composition(msg: CanonicalMessage) -> str:
    """Assign one valid message to exactly one composition bucket (fixed precedence)."""
    etypes = {e.elem_type for e in msg.elements}
    if ElementType.FORWARD in etypes:
        return "forward"
    if ElementType.JSON in etypes:
        return "card_or_share"
    if etypes & _AV_FILE:
        return "media_av_file"
    if ElementType.IMAGE in etypes:
        return "mixed_text_image" if msg.has_analyzable_text else "image_only"
    if msg.has_analyzable_text:
        return "text_only"
    if etypes & _EMOTE:
        return "face_or_emote"
    return "other"


def is_sticker_only(msg: CanonicalMessage) -> bool:
    """True when every image element of an `image_only` message is a sticker."""
    images = [e for e in msg.elements if e.elem_type == ElementType.IMAGE]
    return bool(images) and all(e.sub_type == "sticker" for e in images)
