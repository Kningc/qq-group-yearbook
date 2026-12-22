"""Removes characters nobody can see, before any name, number, or address is looked for.

One of them inside a name or number is enough to hide it from every other rule, while readers and
models still understand it. Unicode properties decide, not a hand-written list.
"""

from __future__ import annotations

import unicodedata

import regex

# Emoji need some of these: joined families, colour or text style, keycaps, regional flags.
_EMOJI = (
    r"\U0001F3F4[\U000E0061-\U000E007A\U000E0030-\U000E0039]{3,6}\U000E007F"
    r"|\p{Extended_Pictographic}\p{EMod}?[\uFE0E\uFE0F]?"
    r"(?:\u200D\p{Extended_Pictographic}\p{EMod}?[\uFE0E\uFE0F]?)*"
    r"|[#*0-9]\uFE0F?\u20E3"
)
_HIDDEN = r"[\p{Default_Ignorable_Code_Point}\p{Cf}]|(?![\t\n\r])\p{Cc}"
_CLEAN_RE = regex.compile(rf"({_EMOJI})|{_HIDDEN}")


def clean_unicode(text: str) -> str:
    """Drop invisible characters and compose accents. Applying it twice changes nothing."""
    if text.isascii() and text.isprintable():
        return text
    return unicodedata.normalize("NFC", _CLEAN_RE.sub(lambda m: m.group(1) or "", text))
