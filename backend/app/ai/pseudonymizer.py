"""Round trip between real members and session codes `P01..Pnn` (ADR-005 §3).

Three text forms exist:
- canonical: what is stored and compared, members as `{{member:key}}`, contacts already masked;
- outbound: canonical text with members as `P01`, the only form that may leave the machine;
- inbound: model output converted back to canonical.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence

from app.ai.link_mask import mask_links
from app.domain.ai_models import PrivacyRisk
from app.domain.ai_stats import member_of_stat, member_stat_key
from app.domain.entities import CanonicalMessage, MemberProfile
from app.domain.enums import DisplayMode, ElementType
from app.domain.ids import MemberKey, MsgId, make_member_key
from app.domain.placeholders import (
    ANY_PLACEHOLDER_RE,
    MEMBER_PLACEHOLDER_RE,
    STAT_PLACEHOLDER_RE,
    member_token,
    stat_token,
)
from app.domain.privacy import UNKNOWN_MEMBER_LABEL
from app.governance.contact_scrub import (
    account_token_pattern,
    normalize_width,
    scrub_accounts_in_text,
    sub_pattern_norm,
)
from app.governance.identity import IdentityPresenter
from app.governance.invisible import clean_unicode

MAX_LINE_CHARS = 400
CODE_RE = re.compile(r"(?<![A-Za-z0-9])P(\d{2,4})(?![0-9])")

_STAT_KEY_RE = re.compile(r"[a-z]+\.[a-z0-9_.-]+")
# Any 7–20 digit run, also when split by single spaces, dashes, or dots.
_LONG_NUMBER_RE = re.compile(r"(?<!\d)\d(?:[ \t\-–—._·]{0,2}\d){6,19}(?!\d)")
_FAKE_CODE_RE = re.compile(r"(?<![A-Za-z0-9])([PpＰｐ])([0-9０-９]{2,4})(?![0-9０-９])")
_STAT_CODE_RE = re.compile(r"(P\d{2,4})\.([a-z_]+)")
_ELEMENT_LABELS = {
    ElementType.FACE: "[表情]",
    ElementType.MARKET_FACE: "[商城表情]",
    ElementType.FORWARD: "[合并转发]",
    ElementType.VIDEO: "[视频]",
    ElementType.AUDIO: "[语音]",
    ElementType.FILE: "[文件]",
    ElementType.JSON: "[卡片]",
    ElementType.WALLET: "[红包]",
}


def _fold(text: str) -> str:
    """Width- and case-insensitive form with exactly one character per input character.

    Folding a few letters (such as U+0130) yields two, which would shift every match; one is kept.
    """
    return "".join(ch.casefold()[:1] or ch for ch in normalize_width(text))


def _escape(raw: str) -> str:
    """Defuse forged placeholders. Codes and invisible characters are handled for all text."""
    return clean_unicode(raw).replace("{{", "〔").replace("}}", "〕")


def _break_codes(text: str) -> str:
    return _FAKE_CODE_RE.sub(r"\1-\2", clean_unicode(text))


def _outside_placeholders(text: str, fn: Callable[[str], str]) -> str:
    parts: list[str] = []
    pos = 0
    for match in ANY_PLACEHOLDER_RE.finditer(text):
        parts.extend((fn(text[pos : match.start()]), match.group(0)))
        pos = match.end()
    parts.append(fn(text[pos:]))
    return "".join(parts)


def _lost_blanks(message: CanonicalMessage) -> dict[int, str]:
    """Blanks that stood before a text element, by element position.

    Import trims every element, so "hello " + "world" would read "helloworld". The message text
    kept the blanks. Only blanks are taken from it; when the two do not line up, nothing is.
    """
    full = message.clean_text
    found: dict[int, str] = {}
    pos = 0
    for i, elem in enumerate(message.elements):
        if elem.elem_type != ElementType.TEXT or not elem.text:
            continue
        start = pos
        while start < len(full) and full[start].isspace():
            start += 1
        if not full.startswith(elem.text, start):
            return {}
        found[i] = full[pos:start]
        pos = start + len(elem.text)
    return found


def excerpt_at(text: str, at: int) -> str:
    """A short piece of the text around a position, for the user to judge."""
    start, end = max(0, at - 16), at + 44
    return f"{'…' if start else ''}{text[start:end]}{'…' if end < len(text) else ''}"


def account_tokens(members: Sequence[MemberProfile]) -> tuple[str, ...]:
    """Every known account identifier, longest first."""
    found = {
        value.strip()
        for m in members
        for value in (m.uid, m.uin, str(m.member_key).split(":", 1)[-1])
        if value and len(value.strip()) >= 5
    }
    return tuple(sorted(found, key=lambda s: (-len(s), s)))


class Pseudonymizer:
    """Canonicalizes chat text, encodes it for the model, and decodes the answer."""

    def __init__(
        self, members: Sequence[MemberProfile], *, codes: Mapping[str, str] | None = None
    ) -> None:
        """`codes` restores the table of an existing job, so its answers decode the same way."""
        presenter = IdentityPresenter(members)
        self.codes: dict[str, str] = {
            str(m.member_key): str(presenter.resolve(m.member_key, DisplayMode.AI)) for m in members
        }
        if codes is not None:
            self.codes = dict(codes)
        self.accounts = account_tokens(members)
        owners: dict[str, set[str]] = {}
        for m in members:
            for raw in (m.custom_display_name, m.latest_group_card, m.latest_nickname):
                # Chat text is escaped before matching, so look for the escaped spelling as well.
                escaped = _break_codes(_escape(raw or ""))
                for name in {_fold(clean_unicode(raw or "").strip()), _fold(escaped.strip())}:
                    if len(name) >= 2:
                        owners.setdefault(name, set()).add(str(m.member_key))
        self._owners = owners
        self._names_re = self._compile_names(owners)

    @staticmethod
    def _compile_names(owners: Mapping[str, set[str]]) -> re.Pattern[str] | None:
        if not owners:
            return None

        def _pattern(name: str) -> str:
            # An ASCII name must stand alone, or "an" would match inside "plan".
            left = r"(?<![a-z0-9_])" if re.match(r"[a-z0-9]", name) else ""
            right = r"(?![a-z0-9_])" if re.search(r"[a-z0-9]$", name) else ""
            return f"{left}{re.escape(name)}{right}"

        ordered = sorted(owners, key=lambda n: (-len(n), n))
        return re.compile("|".join(_pattern(n) for n in ordered))

    # ---- canonical form ------------------------------------------------------------------

    def bind_names(self, text: str) -> str:
        """Turn literal member names into placeholders so later renames and hiding apply."""
        text = _outside_placeholders(text, clean_unicode)
        pattern = self._names_re
        if pattern is None:
            return text

        def _bind(segment: str) -> str:
            out: list[str] = []
            pos = 0
            for match in pattern.finditer(_fold(segment)):
                keys = self._owners[match.group(0)]
                token = member_token(next(iter(keys))) if len(keys) == 1 else "某成员"
                out.extend((segment[pos : match.start()], token))
                pos = match.end()
            return "".join((*out, segment[pos:]))

        return _outside_placeholders(text, _bind)

    def mask(self, text: str) -> str:
        """Mask contacts, accounts, and long numbers outside placeholders until nothing is left."""

        def _once(segment: str) -> str:
            out = scrub_accounts_in_text(segment, self.accounts)
            return sub_pattern_norm(out, _LONG_NUMBER_RE, "[已脱敏号码]")

        for _ in range(3):
            masked = _outside_placeholders(text, _once)
            if masked == text:
                break
            text = masked
        return text

    def _is_real_placeholder(self, token: str) -> bool:
        """Only placeholders this application writes may skip cleaning."""
        member = MEMBER_PLACEHOLDER_RE.fullmatch(token)
        if member:
            return member.group(1) in self.codes
        stat = STAT_PLACEHOLDER_RE.fullmatch(token)
        if stat is None:
            return False
        key = stat.group(1)
        owner = member_of_stat(key)
        if owner is not None:
            return owner in self.codes
        return bool(_STAT_KEY_RE.fullmatch(key)) and self.mask(self.bind_names(key)) == key

    def _defuse(self, text: str) -> str:
        """Open up every other `{{...}}`, so its content is cleaned like ordinary text."""
        return ANY_PLACEHOLDER_RE.sub(
            lambda m: (
                m.group(0)
                if self._is_real_placeholder(m.group(0))
                else m.group(0).replace("{", "〔").replace("}", "〕")
            ),
            text,
        )

    def scrub(self, text: str) -> str:
        """The one entrance for text that will be sent or stored, whatever its source.

        It may already hold real placeholders, such as edited or generated copy. Applying it to
        its own result changes nothing.
        """
        # First alone, so that hidden characters cannot disguise a placeholder; then once more for
        # what was inside the placeholders that turned out to be forged.
        text = self._defuse(_outside_placeholders(text, clean_unicode))
        text = _outside_placeholders(text, _break_codes)
        # Links and e-mail addresses go first: binding a name inside them would split them.
        return self.mask(self.bind_names(mask_links(text, self._owners)))

    def canonical(self, raw: str) -> str:
        """Clean text that cannot hold any real placeholder: chat, captions, and typed options."""
        return self.scrub(_escape(raw))

    def message_text(
        self,
        message: CanonicalMessage,
        authors: Mapping[MsgId, MemberKey],
        captions: Mapping[str, str] | None = None,
    ) -> str:
        """Rebuild one message strictly from `content.elements` in canonical form."""
        has_text = any(e.elem_type == ElementType.TEXT and e.text for e in message.elements)
        parts: list[str] = []
        # An export may cut one sentence into several text elements. Clean them as one text, or an
        # address, number, or name lying across the cut would not be recognized.
        pending: list[str] = []
        blanks = _lost_blanks(message)

        def _flush() -> None:
            parts.append(self.canonical("".join(pending)))
            pending.clear()

        for i, elem in enumerate(message.elements):
            kind = elem.elem_type
            if kind == ElementType.TEXT or (kind == ElementType.MARKDOWN and not has_text):
                pending.append((blanks.get(i, "") if pending else "") + (elem.text or ""))
                continue
            _flush()
            if kind == ElementType.AT:
                if elem.at_type == 1 or (elem.target_uid or "").lower() in {"all", "0"}:
                    parts.append("@全体成员")
                else:
                    parts.append(
                        "@" + self._known(make_member_key(elem.target_uid, elem.target_uin))
                    )
            elif kind == ElementType.REPLY:
                author = authors.get(elem.referenced_msg_id) if elem.referenced_msg_id else None
                parts.append(f"[回复 {self._known(author)}]")
            elif kind == ElementType.IMAGE:
                label = "表情包" if elem.sub_type == "sticker" else "图片"
                # Captions are model output about untrusted pictures, and names can change after
                # they were cached: clean them like chat text every time they are used.
                caption = self.canonical((captions or {}).get((elem.md5 or "").lower(), ""))
                parts.append(f"[{label}：{caption}]" if caption else f"[{label}]")
            elif kind in _ELEMENT_LABELS:
                parts.append(_ELEMENT_LABELS[kind])
        _flush()
        return " ".join(p for p in parts if p).strip()

    def _known(self, key: MemberKey | None) -> str:
        return member_token(str(key)) if str(key) in self.codes else UNKNOWN_MEMBER_LABEL

    # ---- outbound and inbound ------------------------------------------------------------

    def outbound(self, canonical: str) -> str:
        """Replace placeholders by session codes; unknown members never leak their key."""

        def _member(match: re.Match[str]) -> str:
            return self.codes.get(match.group(1), UNKNOWN_MEMBER_LABEL)

        def _stat(match: re.Match[str]) -> str:
            key = match.group(1)
            owner = member_of_stat(key)
            if owner is None:
                return stat_token(key)
            field = key.rsplit("/", 1)[1]
            return stat_token(f"{self.codes.get(owner, 'P00')}.{field}")

        return STAT_PLACEHOLDER_RE.sub(_stat, MEMBER_PLACEHOLDER_RE.sub(_member, canonical))

    def inbound(self, text: str) -> str:
        """Convert model output to canonical form; unknown codes stay visible for the verifier."""
        by_code = {code: key for key, code in self.codes.items()}

        def _stat(match: re.Match[str]) -> str:
            personal = _STAT_CODE_RE.fullmatch(match.group(1))
            owner = by_code.get(personal.group(1)) if personal else None
            if personal is None or owner is None:
                return match.group(0)
            return stat_token(member_stat_key(owner, personal.group(2)))

        def _code(match: re.Match[str]) -> str:
            owner = by_code.get(match.group(0))
            return member_token(owner) if owner is not None else match.group(0)

        restored = STAT_PLACEHOLDER_RE.sub(_stat, _outside_placeholders(text, clean_unicode))
        return self.bind_names(_outside_placeholders(restored, lambda s: CODE_RE.sub(_code, s)))

    def member_for_code(self, code: str | None) -> str | None:
        wanted = (code or "").strip()
        return next((key for key, value in self.codes.items() if value == wanted), None)

    def risks(self, canonical: str, where: str = "") -> list[PrivacyRisk]:
        """What masking left behind in one piece of text, as it would be sent."""
        sent = self.outbound(canonical)
        found: list[PrivacyRisk] = []
        masked = self.outbound(self.mask(canonical))
        account = next(
            (
                m
                for a in self.accounts
                if (m := account_token_pattern(a).search(normalize_width(sent)))
            ),
            None,
        )
        if account is not None or MEMBER_PLACEHOLDER_RE.search(sent):
            at = account.start() if account is not None else 0
            found.append(PrivacyRisk(kind="account", where=where, excerpt=excerpt_at(sent, at)))
        elif masked != sent:
            pairs = enumerate(zip(sent, masked, strict=False))
            at = next((i for i, (a, b) in pairs if a != b), min(len(sent), len(masked)))
            found.append(PrivacyRisk(kind="contact", where=where, excerpt=excerpt_at(sent, at)))
        if self._defuse(canonical) != canonical:
            at = max(0, sent.find("{{"))
            found.append(PrivacyRisk(kind="placeholder", where=where, excerpt=excerpt_at(sent, at)))
        return found
