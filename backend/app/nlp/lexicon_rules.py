"""Compiled group-scoped lexicon rules and curated Chinese/English stopword lists."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import regex

from app.domain.entities import LexiconRule
from app.domain.enums import LexiconRuleType

_URL_STRIP_RE = regex.compile(r"https?://\S+|www\.\S+", regex.IGNORECASE)

CHINESE_STOPWORDS: frozenset[str] = frozenset(
    {
        "的",
        "了",
        "是",
        "在",
        "我",
        "你",
        "他",
        "她",
        "它",
        "们",
        "这",
        "那",
        "个",
        "一",
        "不",
        "没",
        "有",
        "就",
        "都",
        "也",
        "还",
        "很",
        "把",
        "被",
        "让",
        "给",
        "到",
        "去",
        "来",
        "说",
        "看",
        "想",
        "要",
        "会",
        "能",
        "上",
        "下",
        "里",
        "中",
        "和",
        "与",
        "跟",
        "对",
        "为",
        "以",
        "着",
        "过",
        "啊",
        "呢",
        "吧",
        "吗",
        "嘛",
        "哦",
        "嗯",
        "噢",
        "呀",
        "哇",
        "啦",
        "嘞",
        "呗",
        "哈",
        "哈哈",
        "哈哈哈",
        "什么",
        "怎么",
        "为什么",
        "因为",
        "所以",
        "但是",
        "如果",
        "然后",
        "就是",
        "还是",
        "或者",
        "自己",
        "大家",
        "现在",
        "时候",
        "一下",
        "一个",
        "一些",
        "一样",
        "一直",
        "没有",
        "不是",
        "这样",
        "那样",
        "真的",
        "感觉",
        "觉得",
        "其实",
        "应该",
        "已经",
        "可能",
        "比较",
        "虽然",
        "不过",
        "而且",
        "只有",
        "只要",
        "不要",
        "不能",
        "不会",
        "不用",
        "的话",
        "东西",
        "事情",
        "可以",
        "知道",
        "我们",
        "你们",
        "他们",
        "她们",
        "这个",
        "那个",
        "这里",
        "那里",
        "这么",
        "那么",
        "有点",
        "还有",
        "只是",
        "今天",
        "明天",
        "昨天",
        "之后",
        "之前",
        "以前",
        "以后",
        "the",
        "and",
        "for",
        "that",
        "this",
        "with",
        "are",
        "was",
        "were",
        "from",
        "have",
        "has",
        "had",
        "not",
        "but",
        "you",
        "your",
        "http",
        "https",
        "www",
        "com",
        "cn",
        "net",
        "org",
    }
)


def strip_urls(text: str) -> str:
    """Remove HTTP(S)/www URLs before lexical statistics."""
    if not text:
        return ""
    return str(_URL_STRIP_RE.sub(" ", text))


@dataclass(frozen=True)
class CompiledLexicon:
    """Immutable compiled view of active group lexicon rules (zero global state)."""

    merge_terms: tuple[str, ...] = ()
    merge_set: frozenset[str] = frozenset()
    split_map: dict[str, tuple[str, ...]] = None  # type: ignore[assignment]
    alias_map: dict[str, str] = None  # type: ignore[assignment]
    exclude_set: frozenset[str] = frozenset()
    merge_pattern: regex.Pattern[str] | None = None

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


EMPTY_LEXICON = CompiledLexicon()


def compile_lexicon_rules(
    rules: Sequence[LexiconRule],
    *,
    normalize_fn: regex.Pattern[str] | None = None,
) -> CompiledLexicon:
    """Compile active group lexicon rules into an immutable fast-lookup object."""
    _ = normalize_fn
    if not rules:
        return EMPTY_LEXICON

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
    )
