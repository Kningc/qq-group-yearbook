"""Removes addresses, logins, and parameters from chat text (ADR-005 §3).

Text is read one run of non-blank characters at a time, because an address may contain any script.
When a run could be a login or an ordinary sentence, it is treated as a login: losing a few words
is acceptable, sending a password is not.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from app.domain.placeholders import ANY_PLACEHOLDER_RE
from app.governance.contact_scrub import EMAIL_RE, normalize_width, sub_pattern_norm

MAIL_MASK = "[已脱敏邮箱]"
PARAM_MASK = "[已脱敏参数]"

_RUN_RE = re.compile(r"\S+")
# The end of a label written by an earlier pass: text may be cleaned more than once.
_LABEL_END_RE = re.compile(r"(?:[a-z0-9-]+\.)+[a-z]{2,}\]", re.IGNORECASE)
_SCHEME = r"[a-z][a-z0-9+.-]*(?:://|%(?:25)*3A%(?:25)*2F)"  # also percent-encoded addresses
_SCHEME_RE = re.compile(_SCHEME, re.IGNORECASE)
_WEB_SCHEME_RE = re.compile(r"(?:https?|s?ftp|wss?)[:%]", re.IGNORECASE)
_LEADING_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
# Searched only after logins: "www." may also be part of a login's host or password.
_BARE_LINK_RE = re.compile(
    r"(?<![a-z0-9_@.%+-])www\.\S*|(?<![a-z0-9_.%+-])(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?/\S*",
    re.IGNORECASE,
)
_ENCODED_AT_RE = re.compile(r"%(?:25)*40[a-z0-9\[%]", re.IGNORECASE)
# A host is only shown when it cannot be anything else: a dotted name with a letter-only ending,
# then a port, the end, or running text in another script.
_SHOWN_HOST_RE = re.compile(
    r"((?:[a-z0-9-]+\.)+[a-z]{2,})(?::\d{1,5})?(?:[^\x00-\x7f][^:@]*)?", re.IGNORECASE
)
_LABEL = r"[^\s@/:?#.,;!()\[\]，。！；、）】》」』”’]+"
# What may follow the "@" of a login.
_HOST_RE = re.compile(
    rf"(?P<strict>\[[^\s\]]*\]?|[0-9a-f]*::?[0-9a-f:]*:[0-9a-f:]*|{_LABEL}(?:\.{_LABEL})+)"
    rf"|(?P<single>{_LABEL})|(?=/[^\s/])",
    re.IGNORECASE,
)
_ASCII_RE = re.compile(r"[!-~]+")
_LATIN_USER_RE = re.compile(r"[!-9;-~]:")
# Without a Latin name, words after a comma are read as a password only this close to the colon.
_MAX_SPLIT_PASSWORD = 64
_CLOCK_RE = re.compile(r"(?<!\d)\d{1,3}(?::\d{1,3})+(?!\d)")  # also scores
# `X:words@name` has the shape of a login. It passes only when it clearly addresses a person:
# after one of these labels, or when the name belongs to a member or to everyone.
_CREDIT_RE = re.compile(
    r"(?:作者|原作|编剧|导演|主演|主持|主持人|策划|摄影|剪辑|配音|翻译|校对|美工|文案|绘画|画师|作词|作曲|演唱|"
    r"嘉宾|负责人|感谢|致谢|鸣谢|特别感谢|来自|出自|转自|抄送|cc|by|via)",
    re.IGNORECASE,
)
_EVERYONE = ("大家", "全体", "所有人", "各位", "群主", "管理员")
_PERSON = "\ue000"  # stands for each character of a placeholder, so its colon is not read as one
_MAIL_LABEL_RE = re.compile(
    r"(?:邮箱|邮件|电邮|邮址|联系方式|联系|(?<![a-z0-9])(?:e-?mail|mail|mailto)):$", re.IGNORECASE
)
# An address that the e-mail rule covers completely, also when other script follows directly.
_MAIL_HOST_RE = re.compile(
    r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?![a-z0-9-]|\.[a-z0-9]|[/\\?#@]|:[a-z0-9~./-])", re.IGNORECASE
)
_MAIL_INTRO_RE = re.compile(
    r"(?:邮箱|邮件|电邮|邮址|联系|发到|发给|发至|投稿|找)(?:是|为|:)?[a-z0-9._%+-]+$", re.IGNORECASE
)
_MAIL_LOCAL_RE = re.compile(r"[a-z0-9._%+-]+", re.IGNORECASE)
_BREAK_RE = re.compile(r"[，。！；、）】》」』”’]")
_STRUCTURE_RE = re.compile(r"[/\\#&=%]|[!-~]@")

# Parameters without a recognizable address. Names may be long, in any script, or encoded.
_PARAM_RE = re.compile(
    r"(?:[?&#;]|%(?:25)*(?:3F|26|23))[^\s=?&#;]+?(?:=|%(?:25)*3D)\S*"
    r"|(?:token|secret|passw(?:or)?d|pwd|api_?key|access_?key|signature|session(?:_?id)?"
    r"|令牌|密码|口令|密钥)(?:=|%(?:25)*3D)\S+",
    re.IGNORECASE,
)


def mask_links(text: str, names: Collection[str] = ()) -> str:
    """Whole links first: cutting an e-mail address out of `login:pass@host` would leave a login.

    `names` are lowercase member names; `@name` is then known to be a mention, not a host.
    """
    # A Latin name can just as well be a host name, so only other scripts are trusted.
    people = (_PERSON, *_EVERYONE, *(n for n in names if not n.isascii()))

    def _run(match: re.Match[str]) -> str:
        run = match.group(0)
        label = _LABEL_END_RE.match(run) if text.endswith("[链接 ", 0, match.start()) else None
        done = label.end() if label else 0
        return run[:done] + _mask_run(run[done:], people)

    masked = _RUN_RE.sub(_run, text)
    masked = sub_pattern_norm(masked, _PARAM_RE, PARAM_MASK)
    return sub_pattern_norm(masked, EMAIL_RE, MAIL_MASK)


def _normalize(run: str) -> str:
    """Same length as `run`: half-width, with placeholders blanked out."""
    return normalize_width(ANY_PLACEHOLDER_RE.sub(lambda m: _PERSON * len(m.group(0)), run))


def _mask_run(run: str, people: tuple[str, ...]) -> str:
    norm = _normalize(run)
    scheme = _SCHEME_RE.search(norm)
    if scheme is None:
        return _mask_plain(run, people)
    start, login_end = scheme.start(), 0
    if not _WEB_SCHEME_RE.match(scheme.group(0)):
        # name:pa://ss@host: the "scheme" lies inside a password, so the login starts earlier.
        before = max((m.end() for m in _BREAK_RE.finditer(run, 0, start)), default=0)
        at = re.split(r"[/?#]", norm[scheme.end() :], maxsplit=1)[0].rfind("@")
        if ":" in norm[before:start] and at >= 0:
            start, login_end = before, scheme.end() + at + 1 - before
    return _mask_plain(run[:start], people) + _shorten(run[start:], login_end)


def _mask_plain(run: str, people: tuple[str, ...]) -> str:
    """Mask text without a scheme: logins first, then addresses."""
    norm = _normalize(run)
    at = norm.rfind("@")
    while at >= 0:
        start = _login_start(run, norm, at, people)
        if start is not None:
            return _mask_plain(run[:start], people) + _shorten(run[start:], at + 1 - start)
        at = norm.rfind("@", 0, at)
    link = _BARE_LINK_RE.search(norm)
    start = link.start() if link else len(run)
    encoded = _ENCODED_AT_RE.search(norm, 0, start)  # name%3Apass%40host
    if encoded:
        start = max((m.end() for m in _BREAK_RE.finditer(run, 0, encoded.start())), default=0)
    return run[:start] + (_shorten(run[start:], 0) if start < len(run) else "")


def _login_start(run: str, norm: str, at: int, people: tuple[str, ...]) -> int | None:
    """Where the login before this "@" begins, or None when it is a mention, time, or e-mail."""
    host = _HOST_RE.match(norm, at + 1)
    if host is None:
        return None
    single = host.group("single")
    ascii_host = _ASCII_RE.fullmatch(host.group(0)) is not None
    tail = norm[host.end() :]
    has_path = tail[:1] in ("/", "\\", "?", "#") or re.match(r":[\w~./-]", tail) is not None

    mail_host = _MAIL_HOST_RE.match(norm, at + 1) is not None

    start = _segment_start(run, at)
    if ":" not in norm[start:at]:
        start = _split_login_start(run, norm, start, at, is_mail=mail_host)
    login = norm[start:at]
    user_part, colon, password = login.partition(":")

    if not colon:
        if not login:
            return None
        if mail_host and _MAIL_LOCAL_RE.fullmatch(login[-1]):
            return None  # the e-mail rule keeps the words around the address
        if single:  # root@nas:/srv, but not 大家@某人
            return start if has_path and _ASCII_RE.fullmatch(login) else None
        return start
    if single and not has_path:
        without_clock = _CLOCK_RE.sub("", login)
        if ":" not in without_clock and not re.search(r"[a-z]", without_clock, re.IGNORECASE):
            return None  # 8:30@name
        if not password:
            return None  # 注意:@name
        to_person = single.lower().startswith(people) or _CREDIT_RE.fullmatch(user_part)
        if to_person and not ascii_host and not _ASCII_RE.fullmatch(login):
            return None  # 今晚开会：带上本子@成员, 作者：某人@某人
    labelled = _MAIL_LABEL_RE.search(f"{user_part}:") and _MAIL_LOCAL_RE.fullmatch(password)
    if labelled and mail_host:
        return None  # 邮箱:name@host is masked as an e-mail
    return start


def _segment_start(run: str, end: int) -> int:
    return max((m.end() for m in _BREAK_RE.finditer(run, 0, end)), default=0)


def _split_login_start(run: str, norm: str, start: int, at: int, *, is_mail: bool) -> int:
    """Look for a colon before the last comma: the comma may belong to the password."""
    earlier = _CLOCK_RE.sub(lambda m: "0" * len(m.group(0)), norm[:start])
    latin = _LATIN_USER_RE.search(earlier)
    if latin is not None:
        return _segment_start(run, latin.start())
    if is_mail and _MAIL_INTRO_RE.search(norm[start:at]):
        return start  # 大家好：今晚集合，联系name@host
    colon = earlier.rfind(":")
    if colon < 0 or at - colon > _MAX_SPLIT_PASSWORD:
        return start
    return _segment_start(run, colon)


def _shorten(raw: str, login_end: int) -> str:
    """Keep only the host. Following words survive when nothing after them looks like a URL."""
    kept = ""
    norm = normalize_width(raw)
    for stop in _BREAK_RE.finditer(raw, login_end):
        rest = norm[stop.end() :]
        head = _LEADING_SCHEME_RE.sub("", norm[: stop.start()])
        in_login = not login_end and "@" in rest and not re.search(r"[/?#]", head)
        if not in_login and not _STRUCTURE_RE.search(rest):
            raw, kept = raw[: stop.start()], raw[stop.start() :]
            break
    address = _LEADING_SCHEME_RE.sub("", normalize_width(raw))
    # Everything before the last "@" is a login. Anything that is not clearly a host is dropped:
    # a login with an unusual character must not pass for one.
    host = _SHOWN_HOST_RE.fullmatch(re.split(r"[/?#\\]", address, maxsplit=1)[0].rsplit("@", 1)[-1])
    return f"[链接 {host.group(1)}]{kept}" if host else f"[链接]{kept}"
