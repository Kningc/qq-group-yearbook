"""Personal lexical fingerprint via Log-Odds Ratio with Informative Dirichlet Prior.

Implements ADR-001 §2.3 (Monroe et al., 2008):
- Eligibility gates: group analyzable speakers >= 3, member analyzable texts >= 30.
- Prior strength alpha_0 = 200.0 with exact proportional prior (sum(alpha_w) == alpha_0).
- Deterministic tie-breaking: z_score desc -> member_tf desc -> first_ts_ms asc -> term asc.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

FINGERPRINT_MIN_SPEAKERS = 3
FINGERPRINT_MIN_MEMBER_TEXTS = 30
FINGERPRINT_MIN_TERM_TF = 3
FINGERPRINT_ALPHA_0 = 200.0


@dataclass(frozen=True)
class FingerprintTerm:
    """Single distinctive term in a member's lexical fingerprint."""

    term: str
    z_score: float
    log_odds: float
    member_tf: int
    group_tf: int
    member_rate_per_1k: float
    group_rate_per_1k: float
    first_ts_ms: int


@dataclass(frozen=True)
class MemberFingerprint:
    """Personal lexical fingerprint result for one member."""

    member_key: str
    analyzable_text_count: int
    total_tokens: int
    eligible: bool
    reason: str | None
    terms: list[FingerprintTerm]


def compute_personal_fingerprints(
    member_token_lists: Mapping[str, Sequence[Sequence[str]]],
    term_first_ts_by_member: Mapping[str, Mapping[str, int]] | None = None,
    *,
    min_speakers: int = FINGERPRINT_MIN_SPEAKERS,
    min_member_texts: int = FINGERPRINT_MIN_MEMBER_TEXTS,
    min_term_tf: int = FINGERPRINT_MIN_TERM_TF,
    alpha_0: float = FINGERPRINT_ALPHA_0,
    top_n: int = 12,
) -> tuple[bool, list[MemberFingerprint]]:
    """Compute Log-Odds personal lexical fingerprints for all speakers.

    Returns `(group_eligible, member_fingerprints)`.
    """
    active_speakers = [mk for mk, msgs in member_token_lists.items() if len(msgs) > 0]
    if len(active_speakers) < min_speakers:
        return (
            False,
            [
                MemberFingerprint(
                    member_key=mk,
                    analyzable_text_count=len(member_token_lists[mk]),
                    total_tokens=sum(len(t) for t in member_token_lists[mk]),
                    eligible=False,
                    reason=f"全群可分析文本发言人数不足 {min_speakers} 人",
                    terms=[],
                )
                for mk in sorted(active_speakers)
            ],
        )

    bg_counts: Counter[str] = Counter()
    member_counts: dict[str, Counter[str]] = defaultdict(Counter)
    member_totals: dict[str, int] = {}

    for mk in active_speakers:
        mc = member_counts[mk]
        tot = 0
        for toks in member_token_lists[mk]:
            mc.update(toks)
            bg_counts.update(toks)
            tot += len(toks)
        member_totals[mk] = tot

    bg_total = sum(bg_counts.values())
    if bg_total == 0:
        return (False, [])

    # Exact Informative Dirichlet prior: alpha_w = alpha_0 * (c_w / N_bg), sum(alpha_w) == alpha_0
    priors: dict[str, float] = {w: alpha_0 * (cnt / bg_total) for w, cnt in bg_counts.items()}

    results: list[MemberFingerprint] = []
    for mk in sorted(active_speakers):
        text_cnt = len(member_token_lists[mk])
        n_i = member_totals[mk]
        if text_cnt < min_member_texts or n_i == 0:
            results.append(
                MemberFingerprint(
                    member_key=mk,
                    analyzable_text_count=text_cnt,
                    total_tokens=n_i,
                    eligible=False,
                    reason=f"个人有效文本 {text_cnt} 条，低于门槛 {min_member_texts} 条",
                    terms=[],
                )
            )
            continue

        n_j = bg_total - n_i
        if n_j <= 0:
            results.append(
                MemberFingerprint(
                    member_key=mk,
                    analyzable_text_count=text_cnt,
                    total_tokens=n_i,
                    eligible=False,
                    reason="其余成员对照语料不足",
                    terms=[],
                )
            )
            continue

        mc = member_counts[mk]
        first_map = term_first_ts_by_member.get(mk, {}) if term_first_ts_by_member else {}
        scored: list[FingerprintTerm] = []

        for w, y_i in mc.items():
            if y_i < min_term_tf:
                continue
            y_bg = bg_counts[w]
            y_j = y_bg - y_i
            a_w = priors[w]

            denom_i = max(1e-9, n_i + alpha_0 - y_i - a_w)
            denom_j = max(1e-9, n_j + alpha_0 - y_j - a_w)
            num_i = y_i + a_w
            num_j = y_j + a_w

            delta = math.log(num_i / denom_i) - math.log(num_j / denom_j)
            var = (1.0 / num_i) + (1.0 / num_j)
            z = delta / math.sqrt(var)
            if z <= 0.0:
                continue

            scored.append(
                FingerprintTerm(
                    term=w,
                    z_score=round(z, 4),
                    log_odds=round(delta, 4),
                    member_tf=y_i,
                    group_tf=y_bg,
                    member_rate_per_1k=round((y_i / n_i) * 1000.0, 2),
                    group_rate_per_1k=round((y_bg / bg_total) * 1000.0, 2),
                    first_ts_ms=first_map.get(w, 0),
                )
            )

        scored.sort(key=lambda t: (-t.z_score, -t.member_tf, t.first_ts_ms, t.term))
        results.append(
            MemberFingerprint(
                member_key=mk,
                analyzable_text_count=text_cnt,
                total_tokens=n_i,
                eligible=True,
                reason=None,
                terms=scored[:top_n],
            )
        )

    return (True, results)
