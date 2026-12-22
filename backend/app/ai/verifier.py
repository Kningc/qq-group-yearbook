"""Four hard gates plus the human-review gate for generated copy (ADR-005 §6)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field

from app.ai.pseudonymizer import CODE_RE
from app.domain.ai_models import (
    CREATIVE_KINDS,
    MIN_PERSON_MESSAGES,
    AiIssue,
    AiQuote,
    AiSection,
    ReviewDecision,
    SectionKind,
    SectionStatus,
)
from app.domain.ai_stats import member_of_stat
from app.domain.placeholders import (
    ANY_PLACEHOLDER_RE,
    MEMBER_PLACEHOLDER_RE,
    STAT_PLACEHOLDER_RE,
    strip_placeholders,
)
from app.governance.contact_scrub import contains_contact, normalize_width

MIN_INLINE_QUOTE = 6
FICTION_OVERLAP = 8

_NEEDS_EVIDENCE = frozenset(
    {
        SectionKind.KEYWORD,
        SectionKind.ATMOSPHERE,
        SectionKind.STAGE,
        SectionKind.CHRONICLE,
        SectionKind.MEME,
        SectionKind.ROLE,
        SectionKind.HIGHLIGHT,
        SectionKind.INSIGHT,
        SectionKind.AWARD,
    }
)
_ALWAYS_REVIEW = frozenset({SectionKind.ROLE, SectionKind.AWARD, SectionKind.ATMOSPHERE})
_UNKNOWN_RE = re.compile(r"^\W*(?:unknown|n/?a|未知|无法判断|证据不足)\W*$", re.IGNORECASE)
_DIGIT_RE = re.compile(r"[0-9０-９]")
_CN_QUANTITY_RE = re.compile(
    r"百分之|[零〇一二两三四五六七八九十百千万亿几数]*[十百千万亿][零〇一二两三四五六七八九十百千万亿]*"
    r"(?:多|余|来|几)?(?:条|次|人|位|天|个|场|句|张|小时|分钟|倍|成|周|年)"
)
_QUOTED_RE = re.compile(r"[「『“\"]([^「」『』“”\"]{1,400})[」』”\"]")
_EDGE_PUNCT = "，。！？；：、…,.!?;:~～ \"'“”‘’「」『』"
_IRONY_RE = re.compile(
    r"反话|反讽|阴阳怪气|狗头|doge|🐶|bushi|不是（|（不是|\(不是|开玩笑|逗你|骗你的|才怪|呵呵|笑死|手动滑稽",
    re.IGNORECASE,
)
_SENSITIVE_RE = {
    "relation": re.compile(
        r"情侣|暧昧|恋爱|暗恋|喜欢上|闺蜜|兄弟情|默契|搭档|关系|亲密|疏远|冷落|排挤|针对|孤立|和解|吵架|矛盾|冲突|"
        r"依赖|崇拜|讨厌"
    ),
    "motive": re.compile(
        r"故意|有意|想要|想让|试图|企图|为了|目的|动机|心思|刻意|借机|其实是想|不愿|不想|打算"
    ),
    "emotion": re.compile(
        r"开心|高兴|兴奋|生气|愤怒|恼火|难过|伤心|悲伤|失落|孤独|寂寞|焦虑|抑郁|沮丧|委屈|尴尬|害羞|吃醋|嫉妒|感动|"
        r"情绪|心情|崩溃|疲惫|不满|无奈"
    ),
}


@dataclass(frozen=True)
class VerifyContext:
    """Everything the gates compare against, taken from the current dataset only."""

    texts: Mapping[str, str]  # authorized messages still in the dataset, canonical form
    authors: Mapping[str, str]
    labels: Mapping[str, str]
    authorized: AbstractSet[str]
    stat_keys: AbstractSet[str]
    person_counts: Mapping[str, int]
    member_keys: AbstractSet[str]
    account_tokens: Sequence[str] = field(default_factory=tuple)
    # Every real message, also those no model ever saw. Used only to keep fiction apart from real
    # speech on this machine; it grants nothing as evidence.
    all_texts: Callable[[], Iterable[str]] = tuple


def normalize_quote(text: str) -> str:
    """Ignore width, case, spacing, and edge punctuation; inner punctuation still counts."""
    return re.sub(r"\s+", "", normalize_width(text)).lower().strip(_EDGE_PUNCT)


def _is_source_text(quote: str, sources: Sequence[str]) -> bool:
    needle = normalize_quote(quote)
    return bool(needle) and any(needle in normalize_quote(s) for s in sources)


def _shingles(text: str) -> set[str]:
    """Count letters and digits across member placeholders without counting the names."""
    norm = re.sub(r"[\W_]+", "", normalize_width(strip_placeholders(text))).casefold()
    return {norm[i : i + FICTION_OVERLAP] for i in range(len(norm) - FICTION_OVERLAP + 1)}


class SectionVerifier:
    """Checks one section at a time and never repairs content on its own."""

    def __init__(self, ctx: VerifyContext) -> None:
        self._ctx = ctx
        self._real_shingles: set[str] | None = None

    def verify_all(self, sections: Sequence[AiSection]) -> tuple[AiSection, ...]:
        return tuple(self.verify(s) for s in sections)

    def verify(self, section: AiSection) -> AiSection:
        """Return the section with a fresh status, issues, and review flag."""
        ctx = self._ctx
        labels = tuple(ctx.labels[i] for i in section.evidence_ids if i in ctx.labels)
        body = "\n".join(
            [section.title, section.text, *(f"{x.speaker}\n{x.text}" for x in section.lines)]
        )
        clean = section.model_copy(update={"evidence_labels": labels})
        if _UNKNOWN_RE.match(section.text) and not section.lines:
            return clean.model_copy(
                update={
                    "status": SectionStatus.UNKNOWN,
                    "requires_human_review": False,
                    "review": ReviewDecision.PENDING,
                    "issues": (AiIssue(code="UNKNOWN", message="模型认为证据不足，未作判断"),),
                }
            )

        issues = [
            *self._check_empty(section),
            *self._check_placeholders(section, body),
            *self._check_person(section),
            *self._check_privacy(body),
        ]
        quotes = section.quotes
        if section.kind == SectionKind.THEATRE:
            issues += self._check_fiction(section)
        else:
            issues += self._check_evidence(section)
            found, quotes = self._check_quotes(section)
            issues += found
            issues += self._check_numbers(section)
        reasons = self._review_reasons(section)
        blocked = bool(issues)
        return clean.model_copy(
            update={
                "quotes": quotes,
                "status": SectionStatus.BLOCKED if blocked else SectionStatus.PASSED,
                "requires_human_review": bool(reasons),
                "issues": (*issues, *reasons),
            }
        )

    # ---- hard gates ----------------------------------------------------------------------

    @staticmethod
    def _check_empty(section: AiSection) -> list[AiIssue]:
        if section.text.strip() or section.lines:
            return []
        return [AiIssue(code="EMPTY", message="没有正文")]

    def _check_placeholders(self, section: AiSection, body: str) -> list[AiIssue]:
        out: list[AiIssue] = []
        for match in ANY_PLACEHOLDER_RE.finditer(body):
            token = match.group(0)
            member = MEMBER_PLACEHOLDER_RE.fullmatch(token)
            stat = STAT_PLACEHOLDER_RE.fullmatch(token)
            if member and member.group(1) in self._ctx.member_keys:
                continue
            if stat:
                key = stat.group(1)
                owner = member_of_stat(key)
                foreign = owner is not None and section.subject_member_key not in (None, owner)
                if key in self._ctx.stat_keys and not foreign:
                    continue
                out.append(AiIssue(code="UNKNOWN_STAT", message=f"没有登记的统计占位：{key}"))
                continue
            out.append(AiIssue(code="ILLEGAL_PLACEHOLDER", message="包含无法识别的占位符"))
        rest = strip_placeholders(body)
        if "{{" in rest or "}}" in rest:
            out.append(AiIssue(code="ILLEGAL_PLACEHOLDER", message="占位符不完整"))
        if CODE_RE.search(rest):
            out.append(AiIssue(code="UNKNOWN_MEMBER_CODE", message="提到了请求中没有的成员代号"))
        return out

    def _check_person(self, section: AiSection) -> list[AiIssue]:
        subject = section.subject_member_key
        if subject is None:
            if section.kind in {SectionKind.ROLE, SectionKind.AWARD}:
                return [AiIssue(code="NO_SUBJECT", message="没有指明对应的成员")]
            return []
        count = self._ctx.person_counts.get(subject, 0)
        if count >= MIN_PERSON_MESSAGES:
            return []
        return [
            AiIssue(
                code="INSUFFICIENT_SPEECH",
                message=f"该成员有效发言 {count} 条，少于 {MIN_PERSON_MESSAGES} 条，不生成人物评价",
            )
        ]

    def _check_privacy(self, body: str) -> list[AiIssue]:
        if contains_contact(strip_placeholders(body), self._ctx.account_tokens):
            return [AiIssue(code="PRIVACY_LEAK", message="包含账号或联系方式")]
        return []

    def _check_evidence(self, section: AiSection) -> list[AiIssue]:
        out: list[AiIssue] = []
        ids = {*section.evidence_ids, *(q.msg_id for q in section.quotes)}
        for msg_id in sorted(ids):
            if msg_id not in self._ctx.authorized:
                out.append(
                    AiIssue(
                        code="EVIDENCE_OUT_OF_SCOPE", message=f"证据 {msg_id} 不在本次授权片段内"
                    )
                )
            elif msg_id not in self._ctx.texts:
                out.append(
                    AiIssue(
                        code="EVIDENCE_NOT_IN_DATASET", message=f"证据 {msg_id} 已不在当前数据集"
                    )
                )
        if section.kind in _NEEDS_EVIDENCE and not section.evidence_ids:
            out.append(AiIssue(code="NO_EVIDENCE", message="没有给出证据"))
        return out

    def _check_quotes(self, section: AiSection) -> tuple[list[AiIssue], tuple[AiQuote, ...]]:
        out: list[AiIssue] = []
        quotes: list[AiQuote] = []
        for q in section.quotes:
            source = self._ctx.texts.get(q.msg_id)
            if source is not None and not _is_source_text(q.text, [source]):
                out.append(
                    AiIssue(code="QUOTE_MISMATCH", message=f"引语与原文不一致：{q.text[:40]}")
                )
            quotes.append(
                q.model_copy(
                    update={
                        "member_key": self._ctx.authors.get(q.msg_id),
                        "time_label": self._ctx.labels.get(q.msg_id, ""),
                    }
                )
            )
        for quoted in _QUOTED_RE.findall(f"{section.title}\n{section.text}"):
            if len(normalize_quote(quoted)) >= MIN_INLINE_QUOTE and not _is_source_text(
                quoted, self._sources(section)
            ):
                out.append(
                    AiIssue(
                        code="UNVERIFIED_INLINE_QUOTE",
                        message=f"引号内的话在证据原文中找不到：{quoted[:40]}",
                    )
                )
        return out, tuple(quotes)

    def _sources(self, section: AiSection) -> list[str]:
        ids = (*section.evidence_ids, *(q.msg_id for q in section.quotes))
        return [self._ctx.texts[i] for i in ids if i in self._ctx.texts]

    def _check_numbers(self, section: AiSection) -> list[AiIssue]:
        sources = self._sources(section)

        def _drop_real(match: re.Match[str]) -> str:
            return "" if _is_source_text(match.group(1), sources) else match.group(0)

        rest = _QUOTED_RE.sub(_drop_real, f"{section.title}\n{section.text}")
        rest = strip_placeholders(rest)
        if _DIGIT_RE.search(rest) or _CN_QUANTITY_RE.search(rest):
            return [
                AiIssue(
                    code="UNBOUND_NUMBER",
                    message="出现了模型自己写的数字，请改用统计占位或去掉",
                )
            ]
        return []

    def _check_fiction(self, section: AiSection) -> list[AiIssue]:
        """Invented lines must stay clearly apart from what people really said."""
        if section.evidence_ids or section.quotes:
            return [AiIssue(code="FICTION_WITH_EVIDENCE", message="小剧场不能附带真实引语或证据")]
        if self._real_shingles is None:
            self._real_shingles = {s for t in self._ctx.all_texts() for s in _shingles(t)}
        spoken = "".join(x.text for x in section.lines)  # a quote may be split over several lines
        parts = [section.title, section.text, *(x.speaker for x in section.lines), spoken]
        copied = next((s for p in parts for s in _shingles(p) & self._real_shingles), None)
        if copied is None:
            return []
        return [
            AiIssue(
                code="REAL_QUOTE_IN_FICTION",
                message=f"不计成员姓名，与真实发言连续重合至少 {FICTION_OVERLAP} 字（“{copied}”）",
            )
        ]

    # ---- human review --------------------------------------------------------------------

    def _review_reasons(self, section: AiSection) -> list[AiIssue]:
        if section.kind == SectionKind.THEATRE:
            return []
        found: list[tuple[str, str]] = []
        if section.kind in _ALWAYS_REVIEW or section.subject_member_key is not None:
            found.append(("REVIEW_PERSON", "涉及具体人物或整体氛围的判断"))
        if section.inference:
            found.append(("REVIEW_DECLARED", "模型标记为推断"))
        text = strip_placeholders(f"{section.title}\n{section.text}")
        names = {"relation": "人物关系", "motive": "动机", "emotion": "情绪"}
        found.extend(
            (f"REVIEW_{key.upper()}", f"出现对{names[key]}的判断")
            for key, pattern in _SENSITIVE_RE.items()
            if pattern.search(text)
        )
        if section.kind in _NEEDS_EVIDENCE and len(set(section.evidence_ids)) == 1:
            found.append(("REVIEW_SINGLE_EVIDENCE", "只有一条证据，可能误读"))
        if any(_IRONY_RE.search(s) for s in self._sources(section)):
            found.append(("REVIEW_IRONY", "证据里有玩笑或反话的迹象"))
        return [AiIssue(code=c, message=m, blocking=False) for c, m in found]


def is_creative(kind: SectionKind) -> bool:
    return kind in CREATIVE_KINDS
