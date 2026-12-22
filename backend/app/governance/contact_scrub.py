"""Contact and account masking shared by share redaction (M3) and AI pseudonymization (M5)."""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.domain.placeholders import MEMBER_PLACEHOLDER_RE
from app.governance.invisible import clean_unicode

QQ_CONTACT_RE = re.compile(
    r"(?:(?:qq|扣扣|q)\s*(?:号|号码)?|微信号?|群聊账号|联系账号|联系方式|账号)"
    r"\s*(?:是|为)?\s*[:：#]?\s*(?:\d(?:[ \t-]*\d){4,19}|[a-z0-9_-]{5,20})",
    re.IGNORECASE,
)
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
# No \b here: Chinese characters are word characters, so an address touching them would be missed.
EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# 1-to-1 fullwidth -> ASCII translation table preserving exact string length & spans
_FULLWIDTH_TABLE = str.maketrans(
    {chr(code): chr(code - 0xFEE0) for code in range(0xFF01, 0xFF5F)} | {"\u3000": " "}
)


def normalize_width(text: str) -> str:
    """Normalize fullwidth ASCII characters (e.g. ＱＱ / ８３９) 1-to-1 without shifting indices."""
    return text.translate(_FULLWIDTH_TABLE)


def sub_pattern_norm(text: str, pattern: re.Pattern[str], repl: str) -> str:
    """Apply regex against width-normalized text while replacing exact spans in original text."""
    if not text:
        return text
    norm = normalize_width(text)
    matches = list(pattern.finditer(norm))
    if not matches:
        return text
    out: list[str] = []
    pos = 0
    for m in matches:
        out.append(text[pos : m.start()])
        out.append(repl)
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def sub_ci(text: str, needle: str, repl: str) -> str:
    """Case- and fullwidth-insensitive literal substring replacement."""
    if not text or not needle:
        return text
    norm_needle = normalize_width(clean_unicode(needle))
    clean = clean_unicode(text)
    if not norm_needle or norm_needle.lower() not in normalize_width(clean).lower():
        return text
    pat = re.compile(re.escape(norm_needle), re.IGNORECASE)
    return sub_pattern_norm(clean, pat, repl)


def _build_single_char_patterns(ch: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Contextual matchers for single-char hidden member names (avoiding false positives)."""
    esc = re.escape(normalize_width(ch))
    bracketed = re.compile(
        rf"([「『【《（(\[\"'“‘]\s*)({esc})(\s*[」』】》）)\]\"'”’])",
        re.IGNORECASE,
    )
    addressed = re.compile(
        rf"((?:@|群友|成员|感谢|谢谢|致敬)\s*)({esc})(?=$|[\s，。！？、,.!?;:：的与和跟])",
        re.IGNORECASE,
    )
    return bracketed, addressed


def matches_single_char_context(text: str, ch: str) -> bool:
    norm = normalize_width(clean_unicode(text))
    p1, p2 = _build_single_char_patterns(ch)
    return bool(p1.search(norm) or p2.search(norm))


def replace_single_char_context(text: str, ch: str, anon: str) -> str:
    p1, p2 = _build_single_char_patterns(ch)
    out = clean_unicode(text)
    for pat in (p1, p2):
        norm = normalize_width(out)
        matches = list(pat.finditer(norm))
        if not matches:
            continue
        parts: list[str] = []
        pos = 0
        for m in matches:
            parts.append(out[pos : m.start(2)])
            parts.append(anon)
            pos = m.end(2)
        parts.append(out[pos:])
        out = "".join(parts)
    return out


def account_token_pattern(acct: str) -> re.Pattern[str]:
    """Match an account token case/width-insensitively, allowing spaces/hyphens in digit runs."""
    norm = normalize_width(acct).strip()
    if norm.isdigit():
        body = r"[ \t-]*".join(re.escape(ch) for ch in norm)
        return re.compile(rf"(?<!\d){body}(?!\d)")
    return re.compile(re.escape(norm), re.IGNORECASE)


def _scrub_plain_segment(text: str, account_tokens: Sequence[str] = ()) -> str:
    if not text:
        return text
    out = sub_pattern_norm(text, QQ_CONTACT_RE, "[已脱敏账号]")
    out = sub_pattern_norm(out, PHONE_RE, "[已脱敏号码]")
    out = sub_pattern_norm(out, EMAIL_RE, "[已脱敏邮箱]")
    for acct in account_tokens:
        if acct:
            out = sub_pattern_norm(out, account_token_pattern(acct), "[已脱敏账号]")
    return out


def scrub_accounts_in_text(text: str, account_tokens: Sequence[str] = ()) -> str:
    """Scrub contact handles & known member accounts while preserving `{{member:...}}` tokens."""
    if not text:
        return text
    text = clean_unicode(text)
    if "{{member:" not in text.replace(" ", ""):
        return _scrub_plain_segment(text, account_tokens)
    parts: list[str] = []
    pos = 0
    for m in MEMBER_PLACEHOLDER_RE.finditer(text):
        parts.append(_scrub_plain_segment(text[pos : m.start()], account_tokens))
        parts.append(m.group(0))
        pos = m.end()
    parts.append(_scrub_plain_segment(text[pos:], account_tokens))
    return "".join(parts)


def contains_contact(text: str, account_tokens: Sequence[str] = ()) -> bool:
    """Return True if text contains any contact pattern or one of the known accounts."""
    if not text:
        return False
    norm = normalize_width(clean_unicode(text))
    if QQ_CONTACT_RE.search(norm) or PHONE_RE.search(norm) or EMAIL_RE.search(norm):
        return True
    return any(account_token_pattern(acct).search(norm) for acct in account_tokens if acct)
