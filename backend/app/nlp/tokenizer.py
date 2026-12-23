"""Search normalization, group-isolated Chinese tokenization, and per-term three-tier routing.

Design invariants:
- Fullwidth ASCII (U+FF01..U+FF5E) and ideographic space (U+3000) fold to halfwidth,
  plus `.lower()` for case-insensitivity.
- Circled digits (e.g. `⑥`), CJK characters, and Emoji/ZWJ/skin-tone/VS16 sequences are
  preserved verbatim so `⑥⑥⑥` never collides with `666` and `👨‍👩‍👧‍👦` / `👍🏽` match exactly.
- Pure `nlp/` layer: zero SQLite/API/app.storage imports; isolated read-only jieba Tokenizer.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum

import jieba
import regex

from app.nlp.lexicon_rules import (
    EMPTY_LEXICON,
    CompiledLexicon,
    strip_urls,
)
from app.nlp.stopwords import is_stopword

jieba.setLogLevel(logging.WARNING)

_ASCII_WORD_RE = regex.compile(r"[a-z0-9]+")
_CJK_RUN_RE = regex.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_PURE_ASCII_WORD_RE = regex.compile(r"^[a-z0-9]+$")
_SAFE_CJK_OR_ALNUM_RE = regex.compile(r"^[a-z0-9\u3400-\u4dbf\u4e00-\u9fff]+$")
_VALID_ANALYSIS_TOKEN_RE = regex.compile(r"^[a-z0-9\u3400-\u4dbf\u4e00-\u9fff_-]+$")
_EMOJI_OR_MODIFIER_RE = regex.compile(
    r"(?:\p{Extended_Pictographic}|[\u2600-\u27BF]|[\u200d\ufe0e\ufe0f\u20e3]"
    r"|[\U0001F3FB-\U0001F3FF]|[\U0001F1E6-\U0001F1FF])"
)
_PUNCT_OR_FTS_OP_RE = regex.compile(r"[^\p{L}\p{N}]")

_FULLWIDTH_TABLE: dict[int, int] = {0x3000: 0x20}
for _cp in range(0xFF01, 0xFF5F):
    _FULLWIDTH_TABLE[_cp] = _cp - 0xFEE0

# Read-only isolated jieba tokenizer (never mutated by group lexicon rules).
_BASE_JIEBA: jieba.Tokenizer | None = None


def _get_base_tokenizer() -> jieba.Tokenizer:
    global _BASE_JIEBA
    if _BASE_JIEBA is None:
        tok = jieba.Tokenizer()
        tok.initialize()
        _BASE_JIEBA = tok
    return _BASE_JIEBA


class TermRoute(StrEnum):
    """Per-term routing tier for three-tier SQLite Chinese & Emoji search."""

    L1_TOKENS = "L1_TOKENS"
    L2_TRIGRAM = "L2_TRIGRAM"
    L3_EXACT = "L3_EXACT"
    L1_UNION_L3 = "L1_UNION_L3"


@dataclass(frozen=True)
class PlannedTerm:
    """Single parsed and routed search term."""

    raw: str
    normalized: str
    route: TermRoute
    fts_expr: str | None = None


def normalize_for_search(text: str) -> str:
    """Fold fullwidth ASCII & ideographic space to halfwidth and lowercase safely."""
    if not text:
        return ""
    return text.translate(_FULLWIDTH_TABLE).lower()


def escape_fts5_literal(term: str) -> str:
    """Escape any term as a literal FTS5 phrase so operators (AND/OR/NOT/NEAR/*/-/\") never fail."""
    escaped = term.replace('"', '""')
    return f'"{escaped}"'


def build_search_tokens(
    normalized_text: str,
    lexicon: CompiledLexicon | None = None,
) -> str:
    """Tokenize normalized text into ASCII words + CJK unigrams/bigrams + group lexicon terms.

    Used by SQLite `messages_fts_tokens` (L1). Preserves fast O(N) streaming speed during
    large imports while incorporating group merge/split/alias terms when configured.
    """
    if not normalized_text:
        return ""
    tokens: list[str] = []
    seen: set[str] = set()

    def _add(tok: str) -> None:
        if tok and tok not in seen:
            seen.add(tok)
            tokens.append(tok)

    for m in _ASCII_WORD_RE.finditer(normalized_text):
        _add(m.group(0))

    for m in _CJK_RUN_RE.finditer(normalized_text):
        run = m.group(0)
        n = len(run)
        for i in range(n):
            _add(run[i])
            if i + 1 < n:
                _add(run[i : i + 2])
        if 3 <= n <= 4:
            _add(run)

    if lexicon is not None and not lexicon.is_empty:
        # Add matched group merge terms, split outputs, and canonical aliases so FTS L1 finds them.
        if lexicon.merge_pattern is not None:
            for match in lexicon.merge_pattern.finditer(normalized_text):
                term = match.group(0)
                if term in lexicon.split_map:
                    for part in lexicon.split_map[term]:
                        _add(lexicon.resolve_alias(part))
                else:
                    _add(term)
                    canon = lexicon.resolve_alias(term)
                    if canon != term:
                        _add(canon)
        for tok in list(tokens):
            canon = lexicon.resolve_alias(tok)
            if canon != tok:
                _add(canon)

    return " ".join(tokens)


def tokenize_for_analysis(
    text: str,
    lexicon: CompiledLexicon | None = None,
    *,
    remove_stopwords: bool = True,
    min_cjk_len: int = 2,
    min_ascii_len: int = 2,
) -> list[str]:
    """Segment Chinese/mixed chat text with read-only jieba + group-isolated lexicon rules.

    Pipeline:
    1. Strip URLs, normalize fullwidth/case, and drop typed mentions of members;
    2. Pre-segment protected `merge`/`split`/`alias` terms via longest-match regex;
    3. Segment residual spans with read-only `jieba.Tokenizer`;
    4. Expand `split`, map `alias`, filter `exclude`, stopwords, and pure numbers/punct.
    """
    eff_lex = lexicon or EMPTY_LEXICON
    cleaned = eff_lex.strip_mentions(normalize_for_search(strip_urls(text)))
    if not cleaned.strip():
        return []

    tok = _get_base_tokenizer()

    raw_pieces: list[tuple[str, bool]] = []  # (piece, is_protected_atomic)
    if eff_lex.merge_pattern is not None:
        pos = 0
        for m in eff_lex.merge_pattern.finditer(cleaned):
            if m.start() > pos:
                raw_pieces.append((cleaned[pos : m.start()], False))
            raw_pieces.append((m.group(0), True))
            pos = m.end()
        if pos < len(cleaned):
            raw_pieces.append((cleaned[pos:], False))
    else:
        raw_pieces.append((cleaned, False))

    segmented: list[str] = []
    for piece, is_atomic in raw_pieces:
        if is_atomic:
            if piece in eff_lex.split_map:
                segmented.extend(eff_lex.split_map[piece])
            else:
                segmented.append(piece)
        else:
            for seg in tok.cut(piece, HMM=True):
                s = seg.strip()
                if not s:
                    continue
                if s in eff_lex.split_map:
                    segmented.extend(eff_lex.split_map[s])
                else:
                    segmented.append(s)

    result: list[str] = []
    for item in segmented:
        term = eff_lex.resolve_alias(item)
        if not term:
            continue
        if term in eff_lex.exclude_set:
            continue
        if not _VALID_ANALYSIS_TOKEN_RE.match(term):
            continue
        # Exclude pure digits from lexical word tokens (numeric memes handled in meme.overview)
        if term.isdigit():
            continue
        # Explicit group merge/alias targets bypass min-length and stopword filtering
        is_user_kept = term in eff_lex.merge_set or term in eff_lex.alias_map.values()
        if not is_user_kept:
            if _PURE_ASCII_WORD_RE.match(term):
                if len(term) < min_ascii_len:
                    continue
            elif len(term) < min_cjk_len:
                continue
            if remove_stopwords and is_stopword(term):
                continue
        result.append(term)

    return result


def plan_search_terms(query: str) -> list[PlannedTerm]:
    """Split query on whitespace and assign each term its optimal three-tier search route."""
    if not query or not query.strip():
        return []

    raw_terms = [part for part in query.replace("\u3000", " ").split() if part]
    planned: list[PlannedTerm] = []

    for raw in raw_terms:
        norm = normalize_for_search(raw)
        if not norm:
            continue

        if _EMOJI_OR_MODIFIER_RE.search(norm):
            planned.append(PlannedTerm(raw=raw, normalized=norm, route=TermRoute.L3_EXACT))
            continue

        if _PUNCT_OR_FTS_OP_RE.search(norm):
            planned.append(PlannedTerm(raw=raw, normalized=norm, route=TermRoute.L3_EXACT))
            continue

        if _PURE_ASCII_WORD_RE.match(norm):
            fts_expr = escape_fts5_literal(norm)
            route = TermRoute.L1_UNION_L3 if len(norm) <= 2 else TermRoute.L1_TOKENS
            planned.append(PlannedTerm(raw=raw, normalized=norm, route=route, fts_expr=fts_expr))
            continue

        if len(norm) <= 2:
            if _SAFE_CJK_OR_ALNUM_RE.match(norm):
                planned.append(
                    PlannedTerm(
                        raw=raw,
                        normalized=norm,
                        route=TermRoute.L1_UNION_L3,
                        fts_expr=escape_fts5_literal(norm),
                    )
                )
            else:
                planned.append(PlannedTerm(raw=raw, normalized=norm, route=TermRoute.L3_EXACT))
            continue

        planned.append(
            PlannedTerm(
                raw=raw,
                normalized=norm,
                route=TermRoute.L2_TRIGRAM,
                fts_expr=escape_fts5_literal(norm),
            )
        )

    return planned
