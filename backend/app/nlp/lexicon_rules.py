"""Compiled group-scoped lexicon rules."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import regex

from app.domain.entities import LexiconRule
from app.domain.enums import LexiconRuleType

_URL_STRIP_RE = regex.compile(r"https?://\S+|www\.\S+", regex.IGNORECASE)


def strip_urls(text: str) -> str:
    """Remove HTTP(S)/www URLs before lexical statistics."""
    if not text:
        return ""
    return str(_URL_STRIP_RE.sub(" ", text))


def compile_mentions(names: Iterable[str]) -> regex.Pattern[str] | None:
    """Pattern of a typed `@name`, for names as `normalize_for_search` writes them.

    Real mentions lose their name on import; this finds those that are plain text. A name counts
    only as a whole, so `@火锅` stays a word although someone is called 火.
    """
    ordered = sorted({n for n in names if n}, key=lambda n: (-len(n), n))
    if not ordered:
        return None
    options = "|".join(regex.escape(n) for n in ordered)
    return regex.compile(rf"(?<![a-z0-9._%+-])@(?:{options})(?!\w)")


@dataclass(frozen=True)
class CompiledLexicon:
    """Immutable compiled view of active group lexicon rules (zero global state)."""

    merge_terms: tuple[str, ...] = ()
    merge_set: frozenset[str] = frozenset()
    split_map: dict[str, tuple[str, ...]] = None  # type: ignore[assignment]
    alias_map: dict[str, str] = None  # type: ignore[assignment]
    exclude_set: frozenset[str] = frozenset()
    merge_pattern: regex.Pattern[str] | None = None
    mention_pattern: regex.Pattern[str] | None = None

    def __post_init__(self) -> None:
        if self.split_map is None:
            object.__setattr__(self, "split_map", {})
        if self.alias_map is None:
            object.__setattr__(self, "alias_map", {})

    @property
    def is_empty(self) -> bool:
        return not (self.merge_terms or self.split_map or self.alias_map or self.exclude_set)

    def resolve_alias(self, token: str) -> str:
        """Follow alias mapping deterministically (up to 4 hops to avoid cycles)."""
        cur = token
        for _ in range(4):
            nxt = self.alias_map.get(cur)
            if not nxt or nxt == cur:
                break
            cur = nxt
        return cur

    def strip_mentions(self, normalized: str) -> str:
        """Drop typed mentions of members, so that a name is not counted as a word."""
        if self.mention_pattern is None or "@" not in normalized:
            return normalized
        return str(self.mention_pattern.sub(" ", normalized))


EMPTY_LEXICON = CompiledLexicon()


def compile_lexicon_rules(
    rules: Sequence[LexiconRule],
    *,
    member_names: Iterable[str] = (),
) -> CompiledLexicon:
    """Compile active group lexicon rules into an immutable fast-lookup object.

    `member_names` are the normalized names whose typed mentions are not words.
    """
    mentions = compile_mentions(member_names)
    if not rules:
        return CompiledLexicon(mention_pattern=mentions) if mentions else EMPTY_LEXICON

    merges: set[str] = set()
    splits: dict[str, tuple[str, ...]] = {}
    aliases: dict[str, str] = {}
    excludes: set[str] = set()

    for rule in rules:
        if not rule.active:
            continue
        src = rule.source_term.strip().lower()
        if not src:
            continue
        if rule.rule_type == LexiconRuleType.MERGE:
            merges.add(src)
        elif rule.rule_type == LexiconRuleType.SPLIT:
            parts = tuple(p.strip().lower() for p in rule.target_terms if p.strip())
            if parts:
                splits[src] = parts
        elif rule.rule_type == LexiconRuleType.ALIAS:
            canon = (rule.canonical_term or "").strip().lower()
            if canon and canon != src:
                aliases[src] = canon
                if len(src) >= 2:
                    merges.add(src)
                if len(canon) >= 2:
                    merges.add(canon)
        elif rule.rule_type == LexiconRuleType.EXCLUDE:
            excludes.add(src)

    # Also ensure split source terms are matched intact before splitting so jieba won't tear them.
    protected = set(merges) | set(splits.keys())
    ordered_merges = tuple(sorted(protected, key=lambda s: (-len(s), s)))
    pattern = (
        regex.compile("|".join(regex.escape(t) for t in ordered_merges)) if ordered_merges else None
    )

    return CompiledLexicon(
        merge_terms=ordered_merges,
        merge_set=frozenset(merges),
        split_map=splits,
        alias_map=aliases,
        exclude_set=frozenset(excludes),
        merge_pattern=pattern,
        mention_pattern=mentions,
    )
