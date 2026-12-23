"""Unsupervised Chinese & CJK-ASCII new-word discovery via PMI + Left/Right Neighbor Entropy.

Implements ADR-001 §2.2:
- 2-6 char CJK N-grams and CJK+ASCII mixed phrases.
- Gates: tf >= 5, unique_users >= 2, active_days >= 2, PMI >= 2.5, min(H_L, H_R) >= 0.8 bits.
- Corpus < 200 analyzable texts returns high-frequency phrase candidates with INSUFFICIENT_SAMPLE.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

import regex

from app.nlp.lexicon_rules import CompiledLexicon, strip_urls
from app.nlp.stopwords import is_stopword
from app.nlp.tokenizer import normalize_for_search

_CJK_SPAN_RE = regex.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_ASCII_UNIT_RE = regex.compile(r"[a-z0-9]+")
_MIXED_PHRASE_RE = regex.compile(
    r"(?:([a-z0-9]{1,8})([\u3400-\u4dbf\u4e00-\u9fff]{1,4})"
    r"|([\u3400-\u4dbf\u4e00-\u9fff]{1,4})([a-z0-9]{1,8}))"
)

NEWWORD_MIN_CORPUS = 200
NEWWORD_MIN_TF = 5
NEWWORD_MIN_USERS = 2
NEWWORD_MIN_DAYS = 2
NEWWORD_MIN_PMI = 2.5
NEWWORD_MIN_ENTROPY = 0.8
NEWWORD_MAX_LEN = 6


@dataclass(frozen=True)
class NewWordMessageInput:
    """Minimal pure-data record passed from measure layer into new-word discovery."""

    msg_id: str
    member_key: str
    day_key: str
    ts_ms: int
    clean_text: str


@dataclass(frozen=True)
class NewWordCandidate:
    """Discovered candidate term with PMI, neighbor entropies, and provenance."""

    term: str
    tf: int
    unique_users: int
    active_days: int
    pmi: float
    left_entropy: float
    right_entropy: float
    min_entropy: float
    score: float
    first_ts_ms: int
    sample_msg_ids: tuple[str, ...]
    is_mixed: bool = False


@dataclass(frozen=True)
class NewWordDiscoveryResult:
    """Output bundle including corpus-gate status and ranked candidate list."""

    sufficient_corpus: bool
    analyzable_text_count: int
    candidates: list[NewWordCandidate]


def _shannon_entropy(counts: Counter[str]) -> float:
    total = sum(counts.values())
    if total <= 1:
        return 0.0
    ent = 0.0
    for c in counts.values():
        p = c / total
        ent -= p * math.log2(p)
    return ent


@lru_cache(maxsize=256)
def _gram_slices(length: int) -> tuple[tuple[int, int], ...]:
    """Start and end of every N-gram of 2 to 6 characters in a span of this length."""
    return tuple(
        (start, end)
        for start in range(length)
        for end in range(start + 2, min(length, start + NEWWORD_MAX_LEN) + 1)
    )


def discover_new_words(
    messages: Sequence[NewWordMessageInput],
    *,
    lexicon: CompiledLexicon | None = None,
    min_tf: int = NEWWORD_MIN_TF,
    min_users: int = NEWWORD_MIN_USERS,
    min_days: int = NEWWORD_MIN_DAYS,
    min_pmi: float = NEWWORD_MIN_PMI,
    min_entropy: float = NEWWORD_MIN_ENTROPY,
    top_n: int = 40,
) -> NewWordDiscoveryResult:
    """Run deterministic PMI + Left/Right Neighbor Entropy discovery on analyzable messages."""
    corpus_size = len(messages)
    sufficient = corpus_size >= NEWWORD_MIN_CORPUS
    if corpus_size == 0:
        return NewWordDiscoveryResult(
            sufficient_corpus=False, analyzable_text_count=0, candidates=[]
        )

    # Every candidate needs several speakers, so the messages of one member cannot yield any.
    if len({m.member_key for m in messages}) < min_users:
        return NewWordDiscoveryResult(
            sufficient_corpus=sufficient, analyzable_text_count=corpus_size, candidates=[]
        )

    excluded = lexicon.exclude_set if lexicon else frozenset()
    already_merged = lexicon.merge_set if lexicon else frozenset()

    # Pass 1: count unigrams & N-grams (len 1..6) of CJK spans, ASCII units, and mixed phrases.
    # Most of them occur once or twice, so nothing but the count is kept for them.
    ngram_tf: Counter[str] = Counter()
    ascii_tf: Counter[str] = Counter()
    mixed_splits: dict[str, tuple[str, str]] = {}
    total_chars = 0
    normalized: list[str] = []

    for msg in messages:
        norm = normalize_for_search(strip_urls(msg.clean_text))
        if lexicon is not None:
            norm = lexicon.strip_mentions(norm)
        normalized.append(norm)
        if not norm.strip():
            continue
        # Standalone ASCII alphanumeric units for exact mixed-phrase marginal P(ascii)
        ascii_tf.update(_ASCII_UNIT_RE.findall(norm))
        for span in _CJK_SPAN_RE.findall(norm):
            total_chars += len(span)
            ngram_tf.update(span)
            ngram_tf.update([span[a:b] for a, b in _gram_slices(len(span))])
        for mix_m in _MIXED_PHRASE_RE.finditer(norm):
            phrase = mix_m.group(0)
            if len(phrase) > 10:
                continue
            part_l = mix_m.group(1) or mix_m.group(3)
            part_r = mix_m.group(2) or mix_m.group(4)
            if part_l and part_r:
                mixed_splits[phrase] = (part_l, part_r)
            ngram_tf[phrase] += 1
    total_ascii_units = sum(ascii_tf.values())

    wanted = {
        term
        for term, tf in ngram_tf.items()
        # A single repeated character such as "哈哈哈" is not a word either.
        if tf >= min_tf and len(term) >= 2 and len(set(term)) > 1
    }

    # Pass 2: who said the frequent ones, when, and next to what.
    cand_users: dict[str, set[str]] = defaultdict(set)
    cand_days: dict[str, set[str]] = defaultdict(set)
    cand_first_ts: dict[str, int] = {}
    cand_samples: dict[str, list[str]] = defaultdict(list)
    left_neighbors: dict[str, Counter[str]] = defaultdict(Counter)
    right_neighbors: dict[str, Counter[str]] = defaultdict(Counter)

    def note(term: str, msg: NewWordMessageInput, left: str, right: str) -> None:
        cand_users[term].add(msg.member_key)
        cand_days[term].add(msg.day_key)
        if term not in cand_first_ts or msg.ts_ms < cand_first_ts[term]:
            cand_first_ts[term] = msg.ts_ms
        samples = cand_samples[term]
        if len(samples) < 3 and msg.msg_id not in samples:
            samples.append(msg.msg_id)
        left_neighbors[term][left] += 1
        right_neighbors[term][right] += 1

    for idx, (msg, norm) in enumerate(zip(messages, normalized, strict=True)):
        if not norm.strip():
            continue
        for span_m in _CJK_SPAN_RE.finditer(norm):
            span = span_m.group(0)
            for a, b in _gram_slices(len(span)):
                gram = span[a:b]
                if gram in wanted:
                    left = span[a - 1] if a > 0 else f"<B:{idx}:{span_m.start()}>"
                    right = span[b] if b < len(span) else f"<E:{idx}:{span_m.end()}>"
                    note(gram, msg, left, right)
        for mix_m in _MIXED_PHRASE_RE.finditer(norm):
            phrase = mix_m.group(0)
            if phrase in wanted and len(phrase) <= 10:
                l_pos, r_pos = mix_m.start() - 1, mix_m.end()
                left = norm[l_pos] if l_pos >= 0 else f"<B:{idx}:{mix_m.start()}>"
                right = norm[r_pos] if r_pos < len(norm) else f"<E:{idx}:{mix_m.end()}>"
                note(phrase, msg, left, right)

    if total_chars == 0 and not mixed_splits:
        return NewWordDiscoveryResult(
            sufficient_corpus=sufficient, analyzable_text_count=corpus_size, candidates=[]
        )

    denom_chars = max(1, total_chars)
    denom_mixed = max(1, total_chars + total_ascii_units)
    raw_candidates: list[NewWordCandidate] = []

    # In order of first appearance, not of the set, so that equal candidates never swap places.
    for term, tf in ngram_tf.items():
        if term not in wanted:
            continue
        if term in excluded or term in already_merged or is_stopword(term):
            continue

        u_cnt = len(cand_users[term])
        d_cnt = len(cand_days[term])
        if u_cnt < min_users or d_cnt < min_days:
            continue

        is_mixed = term in mixed_splits
        if is_mixed:
            # Exact marginal PMI at ASCII/CJK transition boundary (ADR-001 §2.2)
            part_l, part_r = mixed_splits[term]
            c_left = ascii_tf[part_l] if part_l in ascii_tf else ngram_tf[part_l]
            c_right = ascii_tf[part_r] if part_r in ascii_tf else ngram_tf[part_r]
            if c_left <= 0 or c_right <= 0:
                continue
            p_w = tf / denom_mixed
            p_left = c_left / denom_mixed
            p_right = c_right / denom_mixed
            pmi = math.log2(p_w / (p_left * p_right))
        else:
            p_w = tf / denom_chars
            max_split_prob = 0.0
            for cut in range(1, len(term)):
                p_left = ngram_tf[term[:cut]] / denom_chars
                p_right = ngram_tf[term[cut:]] / denom_chars
                prod = p_left * p_right
                if prod > max_split_prob:
                    max_split_prob = prod
            if max_split_prob <= 0.0:
                continue
            pmi = math.log2(p_w / max_split_prob)

        h_left = _shannon_entropy(left_neighbors[term])
        h_right = _shannon_entropy(right_neighbors[term])
        h_min = min(h_left, h_right)

        if sufficient and (pmi < min_pmi or h_min < min_entropy):
            continue

        score = round(max(0.1, pmi) * (1.0 + h_min) * math.log2(tf + 1.0), 4)
        raw_candidates.append(
            NewWordCandidate(
                term=term,
                tf=tf,
                unique_users=u_cnt,
                active_days=d_cnt,
                pmi=round(pmi, 4),
                left_entropy=round(h_left, 4),
                right_entropy=round(h_right, 4),
                min_entropy=round(h_min, 4),
                score=score,
                first_ts_ms=cand_first_ts[term],
                sample_msg_ids=tuple(cand_samples[term]),
                is_mixed=is_mixed,
            )
        )

    # Sort deterministically: score desc -> tf desc -> first_ts_ms asc -> term asc
    raw_candidates.sort(key=lambda c: (-c.score, -c.tf, c.first_ts_ms, c.term))

    # Suppress redundant fragments strictly contained in higher/similar-frequency longer candidates
    kept: list[NewWordCandidate] = []
    for cand in raw_candidates:
        redundant = False
        for existing in kept:
            if (
                len(existing.term) > len(cand.term)
                and cand.term in existing.term
                and cand.tf <= existing.tf * 1.25
            ):
                redundant = True
                break
        if not redundant:
            kept.append(cand)
        if len(kept) >= top_n:
            break

    return NewWordDiscoveryResult(
        sufficient_corpus=sufficient,
        analyzable_text_count=corpus_size,
        candidates=kept,
    )
