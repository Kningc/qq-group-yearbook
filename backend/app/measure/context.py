"""Isolated MeasureContext implementations separating Class-A FACT from Class-B diagnostics.

Security/Architecture invariant:
- `FactMeasureContext` physically has NO `asset_resolver` attribute and NO disk IO access.
- Only `AssetDiagnosticMeasureContext` exposes read-only `asset_resolver` for Class-B metrics.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.domain.entities import (
    CanonicalMessage,
    Group,
    ImportCounts,
    InteractionEdge,
    LexiconRule,
    MemberProfile,
)
from app.domain.enums import ElementType, InteractionScope
from app.domain.errors import DomainError
from app.domain.ids import MemberKey
from app.domain.metrics import MetricResult
from app.domain.ports import AssetResolver, DatasetView
from app.nlp.lexicon_rules import CompiledLexicon, compile_lexicon_rules
from app.nlp.tokenizer import tokenize_for_analysis


@dataclass(frozen=True)
class MeasureFilter:
    """Runtime global workbench filter applied to a Dataset metric evaluation."""

    start_ts_ms: int | None = None
    end_ts_ms: int | None = None
    member_keys: tuple[MemberKey, ...] = ()
    elem_types: tuple[str, ...] = ()
    interaction_scope: InteractionScope = InteractionScope.ALL
    timezone: str = "Asia/Shanghai"

    def filter_hash(self) -> str:
        payload = {
            "start_ts_ms": self.start_ts_ms,
            "end_ts_ms": self.end_ts_ms,
            "member_keys": sorted(str(k) for k in self.member_keys),
            "elem_types": sorted(self.elem_types),
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:16]


def resolve_timezone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Asia/Shanghai")


def _matches_elem_types(msg: CanonicalMessage, elem_types: tuple[str, ...]) -> bool:
    if not elem_types:
        return True
    wanted = set(elem_types)
    for elem in msg.elements:
        if elem.elem_type.value in wanted:
            return True
        if elem.elem_type == ElementType.IMAGE and elem.sub_type in wanted:
            return True
    return False


#: Texts whose words stay in memory, about 60 MB when full.
MAX_KNOWN_TEXTS = 200_000


@dataclass
class _SharedRunData:
    """In-memory per-evaluation memoization so L1 metrics scan SQLite at most once."""

    dataset_view: DatasetView
    group: Group
    filters: MeasureFilter
    import_diagnostics: dict[str, Any] = field(default_factory=dict)
    lexicon_rules: tuple[LexiconRule, ...] = ()
    #: Words of texts seen before under the same lexicon. Another filter reads the same texts.
    known_tokens: dict[str, list[str]] = field(default_factory=dict)
    _compiled_lexicon: CompiledLexicon | None = None
    _analyzed_tokens: list[list[str]] | None = None
    _all_messages: list[CanonicalMessage] | None = None
    _valid_messages: list[CanonicalMessage] | None = None
    _valid_time_parts: list[tuple[date, int, int, str]] | None = None
    _members: list[MemberProfile] | None = None
    _counts: ImportCounts | None = None
    _interactions: dict[InteractionScope, list[InteractionEdge]] = field(default_factory=dict)

    def compiled_lexicon(self) -> CompiledLexicon:
        if self._compiled_lexicon is None:
            self._compiled_lexicon = compile_lexicon_rules(
                self.lexicon_rules, member_names=self.dataset_view.list_member_names()
            )
        return self._compiled_lexicon

    def analyzed_tokens(self) -> list[list[str]]:
        """Memoized per-valid-message tokenized word list using group-isolated lexicon."""
        if self._analyzed_tokens is None:
            lex = self.compiled_lexicon()
            known = self.known_tokens
            tokens: list[list[str]] = []
            for m in self.valid_messages():
                if not m.has_analyzable_text:
                    tokens.append([])
                    continue
                words = known.get(m.clean_text)
                if words is None:
                    words = tokenize_for_analysis(m.clean_text, lex)
                    if len(known) < MAX_KNOWN_TEXTS:
                        known[m.clean_text] = words
                tokens.append(words)
            self._analyzed_tokens = tokens
        return self._analyzed_tokens

    def valid_time_parts(self, tz: ZoneInfo) -> list[tuple[date, int, int, str]]:
        """Precompute `(local_date, weekday, hour, YYYY-MM)` once using minute-bucket cache."""
        if self._valid_time_parts is None:
            valid = self.valid_messages()
            parts: list[tuple[date, int, int, str]] = []
            minute_cache: dict[int, tuple[date, int, int, str]] = {}
            month_cache: dict[tuple[int, int], str] = {}
            from_ts = datetime.fromtimestamp
            for m in valid:
                min_bucket = m.ts_ms // 60_000
                cached = minute_cache.get(min_bucket)
                if cached is None:
                    dt = from_ts(min_bucket * 60.0, tz=tz)
                    ym = (dt.year, dt.month)
                    m_str = month_cache.get(ym)
                    if m_str is None:
                        m_str = f"{dt.year:04d}-{dt.month:02d}"
                        month_cache[ym] = m_str
                    cached = (dt.date(), dt.weekday(), dt.hour, m_str)
                    minute_cache[min_bucket] = cached
                parts.append(cached)
            self._valid_time_parts = parts
        return self._valid_time_parts

    def all_messages(self) -> list[CanonicalMessage]:
        if self._all_messages is None:
            raw = list(self.dataset_view.iter_messages(self.filters.member_keys))
            if self.filters.elem_types:
                raw = [m for m in raw if _matches_elem_types(m, self.filters.elem_types)]
            self._all_messages = raw
        return self._all_messages

    def valid_messages(self) -> list[CanonicalMessage]:
        if self._valid_messages is None:
            self._valid_messages = [m for m in self.all_messages() if m.is_valid]
        return self._valid_messages

    def members(self) -> list[MemberProfile]:
        if self._members is None:
            self._members = self.dataset_view.list_members()
        return self._members

    def counts(self) -> ImportCounts:
        if self._counts is None:
            if not self.filters.member_keys and not self.filters.elem_types:
                self._counts = self.dataset_view.get_counts()
            else:
                msgs = self.all_messages()
                valid = [m for m in msgs if m.is_valid]
                self._counts = ImportCounts(
                    input_record_count=len(msgs),
                    parsed_record_count=len(msgs),
                    malformed_record_count=0,
                    duplicate_record_count=0,
                    unique_message_count=len(msgs),
                    valid_message_count=len(valid),
                    text_elem_message_count=sum(1 for m in valid if m.has_text_elem),
                    markdown_elem_message_count=sum(1 for m in valid if m.has_markdown_elem),
                    analyzable_text_message_count=sum(1 for m in valid if m.has_analyzable_text),
                )
        return self._counts

    def interactions(self, scope: InteractionScope) -> list[InteractionEdge]:
        if scope not in self._interactions:
            if InteractionScope.ALL not in self._interactions:
                all_edges = list(self.dataset_view.iter_interactions(InteractionScope.ALL))
                if self.filters.member_keys or self.filters.elem_types:
                    allowed_ids = {m.msg_id for m in self.valid_messages()}
                    all_edges = [e for e in all_edges if e.msg_id in allowed_ids]
                self._interactions[InteractionScope.ALL] = all_edges

            if scope != InteractionScope.ALL:
                all_edges = self._interactions[InteractionScope.ALL]
                bots = {m.member_key for m in self.members() if m.is_bot_confirmed}
                if not bots:
                    if scope == InteractionScope.HUMAN_ONLY:
                        self._interactions[scope] = all_edges
                    else:
                        self._interactions[scope] = []
                elif scope == InteractionScope.HUMAN_ONLY:
                    self._interactions[scope] = [
                        e
                        for e in all_edges
                        if e.from_member not in bots and e.to_member not in bots
                    ]
                elif scope == InteractionScope.BOT_HUMAN:
                    self._interactions[scope] = [
                        e for e in all_edges if (e.from_member in bots) != (e.to_member in bots)
                    ]
                else:
                    self._interactions[scope] = [
                        e for e in all_edges if e.from_member in bots and e.to_member in bots
                    ]
        return self._interactions[scope]


class FactMeasureContext:
    """Isolated Class-A FACT context — physically does NOT expose `asset_resolver`."""

    __slots__ = ("_deps", "_shared", "_tz")

    def __init__(
        self,
        shared: _SharedRunData,
        deps: dict[str, MetricResult[Any]],
    ) -> None:
        self._shared = shared
        self._deps = deps
        self._tz = resolve_timezone(shared.filters.timezone)

    @property
    def dataset_view(self) -> DatasetView:
        return self._shared.dataset_view

    @property
    def group(self) -> Group:
        return self._shared.group

    @property
    def filters(self) -> MeasureFilter:
        return self._shared.filters

    @property
    def tz(self) -> ZoneInfo:
        return self._tz

    @property
    def import_diagnostics(self) -> dict[str, Any]:
        return self._shared.import_diagnostics

    def all_messages(self) -> list[CanonicalMessage]:
        return self._shared.all_messages()

    def valid_messages(self) -> list[CanonicalMessage]:
        return self._shared.valid_messages()

    def valid_time_parts(self) -> list[tuple[date, int, int, str]]:
        return self._shared.valid_time_parts(self._tz)

    def members(self) -> list[MemberProfile]:
        return self._shared.members()

    def counts(self) -> ImportCounts:
        return self._shared.counts()

    def interactions(self, scope: InteractionScope | None = None) -> list[InteractionEdge]:
        target_scope = scope or self._shared.filters.interaction_scope
        return self._shared.interactions(target_scope)

    def lexicon_rules(self) -> tuple[LexiconRule, ...]:
        return self._shared.lexicon_rules

    def compiled_lexicon(self) -> CompiledLexicon:
        return self._shared.compiled_lexicon()

    def analyzed_tokens(self) -> list[list[str]]:
        return self._shared.analyzed_tokens()

    def dep(self, metric_id: str) -> MetricResult[Any]:
        if metric_id not in self._deps:
            raise DomainError(f"Requested undeclared or unevaluated dependency '{metric_id}'")
        return self._deps[metric_id]


class AssetDiagnosticMeasureContext(FactMeasureContext):
    """Class-B ASSET_AVAILABILITY context exposing read-only `asset_resolver`."""

    __slots__ = ("_asset_resolver",)

    def __init__(
        self,
        shared: _SharedRunData,
        deps: dict[str, MetricResult[Any]],
        asset_resolver: AssetResolver,
    ) -> None:
        super().__init__(shared, deps)
        self._asset_resolver = asset_resolver

    @property
    def asset_resolver(self) -> AssetResolver:
        return self._asset_resolver
