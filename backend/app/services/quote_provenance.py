"""Decide which reports quote an import that is about to be deleted (ADR-004 §2.5).

A report's version pins list its imports, and that list wins. Only reports saved by older versions
can quote an import they do not list. Matching text and time show that two messages look alike, not
that one is the origin: the real origin may have been deleted long ago. So an unlisted import counts
as quoted only when the exact message is known, from the excerpt's internal `source` record or from
the pin it was made of, and the import was provably selected when the excerpt was taken. Being
stored at that time, or selected today, proves nothing. All other look-alikes are reported as
uncertain and never delete a report.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.entities import CanonicalMessage
from app.domain.enums import ImportStatus
from app.domain.ids import GroupId, ImportId
from app.governance.contact_scrub import scrub_accounts_in_text
from app.measure.context import resolve_timezone
from app.services.studio_snapshot_builder import (
    QUOTE_SOURCE_VERSION,
    QUOTE_TIME_FORMAT,
    collect_member_account_tokens,
    quote_source,
    quote_time_label,
    render_placeholder_quote,
)
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.members import SqliteMemberRepository
from app.storage.repos.messages import SqliteMessageRepository
from app.storage.repos.pins import SqlitePinRepository
from app.storage.repos.recap import SqliteRecapRepository

# Whether a reply target resolves depends on the dataset, so its author never decides a match.
_REPLY_RE = re.compile(r"\[回复 [^\]]*\]")
_MINUTE_MS = 60_000

# message + the imports that carry this exact variant
_Candidate = tuple[CanonicalMessage, frozenset[str]]


@dataclass(frozen=True)
class QuoteAudit:
    """Reports whose version pins omit the import: proven to quote it, or impossible to tell."""

    affected: frozenset[str]
    uncertain: frozenset[str]


class _Verdict(IntEnum):
    CLEAR = 0
    UNCERTAIN = 1
    AFFECTED = 2


@dataclass(frozen=True)
class _Excerpt:
    """One stored quote with the context needed to judge it."""

    quote: dict[str, Any]  # the live payload entry; `settle` writes evidence into it
    item: Mapping[str, Any]
    index: int
    listed: frozenset[str]  # imports named by the report's version pins
    tz: ZoneInfo

    @property
    def source(self) -> dict[str, Any] | None:
        """The internal origin record, unless an outdated rule wrote it."""
        source = self.quote.get("source")
        trusted = isinstance(source, dict) and source.get("v") == QUOTE_SOURCE_VERSION
        return source if trusted else None

    def minute_in_span(self) -> int | None:
        """Full minute of the quote if its label fits the pinned time span exactly once."""
        start, end = self.item.get("start_ts_ms"), self.item.get("end_ts_ms")
        if start is None or end is None:
            return None
        first, last = (datetime.fromtimestamp(t / 1000, tz=self.tz).year for t in (start, end))
        fits: set[int] = set()
        for year in range(first, last + 1):
            try:
                local = datetime.strptime(
                    f"{year}-{self.quote.get('ts_label')}", f"%Y-{QUOTE_TIME_FORMAT}"
                )
            except ValueError:  # 29 February in a common year
                continue
            minute = int(local.replace(tzinfo=self.tz).timestamp() * 1000) // _MINUTE_MS
            if start // _MINUTE_MS <= minute <= end // _MINUTE_MS:
                fits.add(minute)
        return fits.pop() if len(fits) == 1 else None


def _minute(candidate: _Candidate) -> int:
    return candidate[0].ts_ms // _MINUTE_MS


def _imports(candidates: Iterable[_Candidate]) -> set[str]:
    return {i for _msg, imports in candidates for i in imports}


@dataclass(frozen=True)
class _PinRef:
    """What a surviving pin says about its excerpts."""

    msg_ids: tuple[str, ...]
    scope: frozenset[str] | None  # imports its excerpts were certainly taken from


@dataclass
class _Lookup:
    """Everything the current database can tell about one excerpt."""

    alike: list[_Candidate]  # same sender and time
    exact: list[_Candidate]  # ... and same text
    original: list[_Candidate]  # stored variants of the one message the pin names, if known
    pin: _PinRef | None
    minute: int | None


class QuoteProvenanceAuditor:
    """Judges stored report excerpts before an import, and the evidence in it, disappears."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        recap_repo: SqliteRecapRepository,
        message_repo: SqliteMessageRepository,
        member_repo: SqliteMemberRepository,
        pin_repo: SqlitePinRepository,
    ) -> None:
        self._group_repo = group_repo
        self._recap_repo = recap_repo
        self._message_repo = message_repo
        self._member_repo = member_repo
        self._pin_repo = pin_repo

    def audit(self, group_id: GroupId, import_id: ImportId) -> QuoteAudit:
        """Classify every report of the group that does not list `import_id` as a source."""
        evidence = self._evidence(group_id)
        found: dict[_Verdict, set[str]] = defaultdict(set)
        for plan in self._recap_repo.list_plans_for_group(group_id):
            if str(import_id) in plan.version_pins.import_ids or plan.snapshot_id is None:
                continue
            snap = self._recap_repo.get_snapshot(plan.snapshot_id)
            if snap is None:
                continue
            excerpts = _excerpts(
                snap.payload,
                plan.version_pins.import_ids,
                plan.version_pins.timezone,
            )
            verdicts = (evidence.judge(x, str(import_id)) for x in excerpts)
            found[max(verdicts, default=_Verdict.CLEAR)].add(str(plan.plan_id))
        return QuoteAudit(
            affected=frozenset(found[_Verdict.AFFECTED]),
            uncertain=frozenset(found[_Verdict.UNCERTAIN]),
        )

    def settle(self, group_id: GroupId) -> None:
        """Write down what is certain about older excerpts while the imports can still tell.

        Without this, deleting one source would later make another import with similar messages
        look like the origin. Only internal evidence is added, never report content.
        """
        evidence = self._evidence(group_id)
        for plan in self._recap_repo.list_plans_for_group(group_id):
            snap = (
                self._recap_repo.get_snapshot(plan.snapshot_id)
                if plan.snapshot_id is not None
                else None
            )
            if snap is None:
                continue
            excerpts = _excerpts(
                snap.payload,
                plan.version_pins.import_ids,
                plan.version_pins.timezone,
            )
            if any([evidence.settle(x) for x in excerpts]):
                self._recap_repo.save_snapshot(snap)

    def _evidence(self, group_id: GroupId) -> _GroupEvidence:
        return _GroupEvidence(
            group_id,
            self._message_repo,
            self._member_repo,
            live_imports=frozenset(
                str(i.import_id)
                for i in self._group_repo.list_imports(group_id)
                if i.status == ImportStatus.COMMITTED
            ),
            pins={
                p.pin_id: _PinRef(
                    tuple(str(m) for m in p.quoted_msg_ids),
                    frozenset(map(str, p.scope_import_ids)) if p.scope_import_ids else None,
                )
                for p in self._pin_repo.list_group_pins(group_id)
            },
        )


def _excerpts(
    payload: Mapping[str, Any], listed: Iterable[str], timezone: str
) -> Iterator[_Excerpt]:
    for item in payload.get("pinned_items") or []:
        for index, quote in enumerate(item.get("quotes") or []):
            yield _Excerpt(quote, item, index, frozenset(listed), resolve_timezone(timezone))


class _GroupEvidence:
    """Live imports, pins, and lazily loaded messages of one group."""

    def __init__(
        self,
        group_id: GroupId,
        message_repo: SqliteMessageRepository,
        member_repo: SqliteMemberRepository,
        *,
        live_imports: frozenset[str],
        pins: dict[str, _PinRef],
    ) -> None:
        self._group_id = group_id
        self._message_repo = message_repo
        self._member_repo = member_repo
        self._live_imports = live_imports
        self._pins = pins
        self._by_member: dict[str, list[_Candidate]] = {}
        self._tokens: tuple[str, ...] | None = None

    # ---- decisions ---------------------------------------------------------------------

    def judge(self, x: _Excerpt, target: str) -> _Verdict:
        source = x.source
        known = set(source["import_ids"]) if source else set()
        if known & x.listed or x.quote.get("listed_sources"):
            return _Verdict.CLEAR
        found = self._look_up(x)
        if source:
            covered = target not in known or bool(_imports(found.exact) & x.listed)
            return _Verdict.CLEAR if covered else _Verdict.AFFECTED

        if not found.exact:
            near = _imports(found.alike)
            unclear = target in near and not near & x.listed
            return _Verdict.UNCERTAIN if unclear else _Verdict.CLEAR
        by_minute: dict[int, set[str]] = defaultdict(set)
        for c in found.exact:
            by_minute[_minute(c)] |= c[1]
        if not any(target in held and not held & x.listed for held in by_minute.values()):
            return _Verdict.CLEAR
        origin = self._proven_origin(x, found)
        proven = origin is not None and target in origin[1]
        return _Verdict.AFFECTED if proven else _Verdict.UNCERTAIN

    def settle(self, x: _Excerpt) -> bool:
        """Record certain facts in the quote; return whether anything changed."""
        source = x.source
        changed = source is None and x.quote.pop("source", None) is not None
        if (source and set(source["import_ids"]) & x.listed) or x.quote.get("listed_sources"):
            return changed
        found = self._look_up(x)
        if source is None and (origin := self._proven_origin(x, found)) is not None:
            x.quote["source"] = quote_source(*origin)
            changed = True
        # A listed import holding the same words at that very time covers the excerpt for good,
        # whichever of the look-alike messages it was taken from.
        if found.minute is not None and (listed := _imports(found.exact) & x.listed):
            x.quote["listed_sources"] = sorted(listed)
            changed = True
        return changed

    def _proven_origin(self, x: _Excerpt, found: _Lookup) -> _Candidate | None:
        """The exact message and the selected imports it was quoted from, if that is provable."""
        if found.pin is None or found.pin.scope is None:
            return None
        scope = found.pin.scope
        in_scope = [(msg, held & scope) for msg, held in found.original if held & scope]
        if len(in_scope) != 1:
            return None
        listed_known = bool(in_scope[0][1] & x.listed) or x.listed <= self._live_imports
        # Otherwise a listed import that is already gone may have held the same words.
        return in_scope[0] if listed_known else None

    # ---- matching ----------------------------------------------------------------------

    def _look_up(self, x: _Excerpt) -> _Lookup:
        label = str(x.quote.get("ts_label"))
        wanted = self._comparable(str(x.quote.get("text")))
        alike = [c for c in self._messages_by(x) if quote_time_label(c[0].ts_ms, x.tz) == label]
        exact = [c for c in alike if self._comparable(render_placeholder_quote(c[0], {})) == wanted]
        # Quotes keep the order of the pin's messages, so equal counts give the exact message.
        pin = self._pins.get(str(x.item.get("pin_id")))
        named = (
            pin.msg_ids[x.index]
            if pin is not None and len(pin.msg_ids) == len(x.item.get("quotes") or [])
            else None
        )
        original = [c for c in exact if str(c[0].msg_id) == named]
        minutes = {_minute(c) for c in original}
        if x.source:
            minute: int | None = int(x.source["ts_ms"]) // _MINUTE_MS
        elif original:
            minute = minutes.pop() if len(minutes) == 1 else None
        else:
            minute = x.minute_in_span()
        if minute is not None:
            alike = [c for c in alike if _minute(c) == minute]
            exact = [c for c in exact if _minute(c) == minute]
        return _Lookup(alike, exact, original, pin, minute)

    def _messages_by(self, x: _Excerpt) -> list[_Candidate]:
        key = str(x.quote.get("member_key"))
        if key not in self._by_member:
            self._by_member[key] = self._message_repo.list_member_variants(self._group_id, key)
        return self._by_member[key]

    def _comparable(self, text: str) -> str:
        if self._tokens is None:
            self._tokens = collect_member_account_tokens(
                self._member_repo.list_members(self._group_id)
            )
        return _REPLY_RE.sub("[回复]", scrub_accounts_in_text(text, self._tokens))
