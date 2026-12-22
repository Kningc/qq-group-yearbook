"""Pure helper routines for word_topic L2 metrics (kept separate to avoid god-files)."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any
from urllib.parse import urlparse

import regex

from app.domain.entities import CanonicalMessage
from app.domain.enums import ElementType
from app.nlp.lexicon_rules import strip_urls

_PUNCT_ONLY_RE = regex.compile(r"^[\s\p{P}\p{S}]+$")
_ABBREV_RE = regex.compile(r"(?<![a-z0-9])[a-z]{2,6}(?![a-z0-9])")
_KAOMOJI_RE = regex.compile(
    r"(?:\([^()\n\r]{2,12}\)|（[^（）\n\r]{2,12}）|\b(?:qaq|qwq|awa|owo|uwu|orz|t_t|x_x|o_o|=_=)\b"
    r"|[><^T;=\-][_.\-ωoO0▽∀皿▽・][><^T;=\-])",
    regex.IGNORECASE,
)
_KAOMOJI_GLYPH_RE = regex.compile(r"[ω▽∀皿・°□╯┻━☆✧≧≦╯╰╥﹏ฅʕ•ᴥ•ʔ>_<^T;=]")
_QUESTION_CUE_RE = regex.compile(
    r"(?:[?？]\s*$|请问|怎么(?:办|弄|样|回事)?|为啥|为什么|有没有|谁知道|求问|大佬.*吗|能.*吗|行不行|是不是)"
)

_HOSTING_DOMAINS: frozenset[str] = frozenset(
    {
        "gchat.qpic.cn",
        "c2cpicdw.qpic.cn",
        "multimedia.nt.qq.com.cn",
        "p.qlogo.cn",
        "qlogo.cn",
        "qpic.cn",
        "gtimg.cn",
        "store.gqt.qq.com",
    }
)

_DOMAIN_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("bilibili", ("bilibili.com", "b23.tv")),
    ("github", ("github.com", "gist.github.com", "githubusercontent.com")),
    ("zhihu", ("zhihu.com",)),
    ("weibo", ("weibo.com", "weibo.cn")),
    ("xiaohongshu", ("xiaohongshu.com", "xhslink.com")),
    ("douyin", ("douyin.com", "iesdouyin.com")),
    ("wechat", ("mp.weixin.qq.com", "weixin.qq.com")),
    ("music", ("music.163.com", "y.qq.com", "spotify.com")),
    ("video", ("youtube.com", "youtu.be", "twitch.tv", "nicovideo.jp")),
    ("docs", ("feishu.cn", "docs.qq.com", "notion.so", "wikipedia.org", "arxiv.org")),
)

_COMMON_NON_ABBREV: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "you",
        "are",
        "not",
        "but",
        "all",
        "can",
        "had",
        "her",
        "was",
        "one",
        "our",
        "out",
        "has",
        "his",
        "how",
        "its",
        "may",
        "new",
        "now",
        "old",
        "see",
        "two",
        "way",
        "who",
        "did",
        "get",
        "let",
        "put",
        "say",
        "she",
        "too",
        "use",
        "this",
        "that",
        "with",
        "from",
        "have",
        "what",
        "when",
        "will",
        "http",
        "https",
        "www",
        "com",
        "net",
        "org",
        "html",
        "json",
        "true",
        "false",
        "null",
    }
)


def is_punct_only(text: str) -> bool:
    stripped = strip_urls(text).strip()
    return bool(stripped) and bool(_PUNCT_ONLY_RE.match(stripped))


def extract_kaomojis(text: str) -> list[str]:
    cleaned = strip_urls(text)
    if not cleaned:
        return []
    hits: list[str] = []
    for m in _KAOMOJI_RE.finditer(cleaned):
        val = m.group(0).strip()
        if val.startswith(("(", "（")) and not _KAOMOJI_GLYPH_RE.search(val):
            continue
        if len(val) >= 3:
            hits.append(val)
    return hits


def extract_abbrevs(text: str) -> list[str]:
    cleaned = strip_urls(text).lower()
    if not cleaned:
        return []
    return [
        m.group(0) for m in _ABBREV_RE.finditer(cleaned) if m.group(0) not in _COMMON_NON_ABBREV
    ]


def compute_punct_vector(text: str) -> dict[str, int]:
    cleaned = strip_urls(text)
    return {
        "question": cleaned.count("?") + cleaned.count("？"),
        "exclaim": cleaned.count("!") + cleaned.count("！"),
        "ellipsis": len(regex.findall(r"\.{3,}|…+", cleaned)),
        "tilde": cleaned.count("~") + cleaned.count("～"),
        "comma_period": (cleaned.count(",") + cleaned.count("，") + cleaned.count("。")),
        "brackets": (
            cleaned.count("(") + cleaned.count("（") + cleaned.count("[") + cleaned.count("【")
        ),
    }


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (na * nb)


def is_suspected_question(text: str) -> bool:
    cleaned = strip_urls(text).strip()
    if len(cleaned) < 2:
        return False
    return bool(_QUESTION_CUE_RE.search(cleaned))


def classify_url(raw_url: str) -> tuple[str, str] | None:
    """Return `(category, domain)` or None if URL is a resource-hosting CDN URL."""
    try:
        parsed = urlparse(raw_url if "://" in raw_url else f"https://{raw_url}")
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if not host or "." not in host:
        return None
    if any(host == d or host.endswith(f".{d}") for d in _HOSTING_DOMAINS):
        return None
    for cat, suffixes in _DOMAIN_CATEGORIES:
        if any(host == s or host.endswith(f".{s}") for s in suffixes):
            return cat, host
    return "unknown", host


def extract_card_urls(msg: CanonicalMessage) -> list[str]:
    urls: list[str] = []
    for elem in msg.elements:
        if elem.elem_type == ElementType.JSON:
            if elem.url:
                urls.append(elem.url)
            extra_url = elem.extra_json.get("url")
            if isinstance(extra_url, str) and extra_url and extra_url != elem.url:
                urls.append(extra_url)
    return urls


def build_period_trends(
    period_order: list[str],
    period_totals: Counter[str],
    period_term_docs: dict[str, Counter[str]],
    period_term_tf: dict[str, Counter[str]],
    period_term_samples: dict[str, dict[str, list[str]]],
    term_first_ts: dict[str, int],
    *,
    top_terms_pool: list[str],
) -> dict[str, Any]:
    """Compute per-1k mention rates, rising/cooling/new/comeback (with base=0 guard), & surges."""
    if not period_order:
        return {
            "periods": [],
            "series": [],
            "rising": [],
            "cooling": [],
            "new_entry": [],
            "comeback": [],
            "surges": [],
        }

    periods_meta = [
        {"period": p, "analyzable_text_count": period_totals.get(p, 0)} for p in period_order
    ]

    def _rate(p: str, term: str) -> float:
        denom = period_totals.get(p, 0)
        if denom <= 0:
            return 0.0
        return round((period_term_docs[p].get(term, 0) / denom) * 1000.0, 2)

    series: list[dict[str, Any]] = []
    for term in top_terms_pool[:15]:
        points = [
            {
                "period": p,
                "doc_freq": period_term_docs[p].get(term, 0),
                "tf": period_term_tf[p].get(term, 0),
                "mention_rate": _rate(p, term),
                "sample_msg_ids": period_term_samples[p].get(term, [])[:2],
            }
            for p in period_order
        ]
        series.append({"term": term, "points": points})

    # Rising / cooling / new_entry / comeback compare latest non-empty period vs previous
    non_empty = [p for p in period_order if period_totals.get(p, 0) > 0]
    rising: list[dict[str, Any]] = []
    cooling: list[dict[str, Any]] = []
    new_entry: list[dict[str, Any]] = []
    comeback: list[dict[str, Any]] = []

    if len(non_empty) >= 2:
        curr_p = non_empty[-1]
        prev_p = non_empty[-2]
        earlier_ps = non_empty[:-2]
        prev_denom = period_totals.get(prev_p, 0)
        base_ok = prev_denom >= 20

        all_terms = set(period_term_docs[curr_p].keys()) | set(period_term_docs[prev_p].keys())
        for term in all_terms:
            c_doc = period_term_docs[curr_p].get(term, 0)
            p_doc = period_term_docs[prev_p].get(term, 0)
            if c_doc < 2 and p_doc < 2:
                continue
            c_rate = _rate(curr_p, term)
            p_rate = _rate(prev_p, term)
            delta = round(c_rate - p_rate, 2)
            # Base=0 guard: NEVER emit percentage growth when prev_doc == 0 or base < 20!
            growth_pct = (
                round(((c_rate - p_rate) / p_rate) * 100.0, 2)
                if (base_ok and p_doc > 0 and p_rate > 0.0)
                else None
            )
            entry = {
                "term": term,
                "curr_period": curr_p,
                "prev_period": prev_p,
                "curr_doc_freq": c_doc,
                "prev_doc_freq": p_doc,
                "curr_rate": c_rate,
                "prev_rate": p_rate,
                "delta_rate": delta,
                "growth_pct": growth_pct,
                "first_ts_ms": term_first_ts.get(term, 0),
                "sample_msg_ids": period_term_samples[curr_p].get(term, [])[:3],
            }
            if p_doc == 0 and c_doc >= 2:
                seen_earlier = any(period_term_docs[ep].get(term, 0) > 0 for ep in earlier_ps)
                if seen_earlier:
                    comeback.append(entry)
                else:
                    new_entry.append(entry)
            elif delta > 0 and c_doc >= 2:
                rising.append(entry)
            elif delta < 0 and p_doc >= 2:
                cooling.append(entry)

        rising.sort(key=lambda r: (-float(r["delta_rate"]), int(r["first_ts_ms"]), str(r["term"])))
        cooling.sort(key=lambda r: (float(r["delta_rate"]), int(r["first_ts_ms"]), str(r["term"])))
        new_entry.sort(
            key=lambda r: (-int(r["curr_doc_freq"]), int(r["first_ts_ms"]), str(r["term"]))
        )
        comeback.sort(
            key=lambda r: (-int(r["curr_doc_freq"]), int(r["first_ts_ms"]), str(r["term"]))
        )

    # Surge detection: per-term Z-score across periods (requires >= 3 periods)
    surges: list[dict[str, Any]] = []
    if len(period_order) >= 3:
        term_period_rates: dict[str, list[float]] = defaultdict(list)
        for term in top_terms_pool[:60]:
            rates = [_rate(p, term) for p in period_order]
            term_period_rates[term] = rates
            mean_r = sum(rates) / len(rates)
            var_r = sum((x - mean_r) ** 2 for x in rates) / len(rates)
            std_r = math.sqrt(var_r)
            if std_r <= 1e-6:
                continue
            for idx, p in enumerate(period_order):
                doc_cnt = period_term_docs[p].get(term, 0)
                if doc_cnt < 3:
                    continue
                z = (rates[idx] - mean_r) / std_r
                if z >= 1.8:
                    surges.append(
                        {
                            "term": term,
                            "period": p,
                            "doc_freq": doc_cnt,
                            "mention_rate": rates[idx],
                            "baseline_rate": round(mean_r, 2),
                            "z_score": round(z, 2),
                            "sample_msg_ids": period_term_samples[p].get(term, [])[:3],
                        }
                    )
        surges.sort(key=lambda s: (-float(s["z_score"]), -int(s["doc_freq"]), str(s["term"])))

    return {
        "periods": periods_meta,
        "series": series,
        "rising": rising[:15],
        "cooling": cooling[:15],
        "new_entry": new_entry[:15],
        "comeback": comeback[:15],
        "surges": surges[:20],
    }
