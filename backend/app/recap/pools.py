"""Candidates each block can show, already filtered by the current privacy rules.

Cards, posters, embedded pictures and the picker all read these lists, so they always agree.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import replace
from itertools import zip_longest
from typing import Any

from app.domain.moments import moment_span, moment_target
from app.recap.ai_words import meaning_of, score_of, too_ordinary, words_for
from app.recap.blocks import GROUP_BLOCKS, PERSONAL_BLOCKS, Candidate
from app.recap.privacy_guard import (
    LivePrivacyContext,
    contains_sensitive_share_term,
    resolve_safe_share_name,
    resolve_safe_share_title,
    sanitize_share_text,
)
from app.recap.wording import day_text, event_title, spans_years

_MAX_SHORT_MEME_LEN = 12
_MAX_OPENING_LEN = 20
_LIMITS = {
    (card_id, spec.id): spec.pool
    for card_id, specs in (*GROUP_BLOCKS.items(), *PERSONAL_BLOCKS.items())
    for spec in specs
}


def metric_data(payload: Mapping[str, Any], metric_id: str) -> dict[str, Any]:
    entry = (payload.get("metrics") or {}).get(metric_id) or {}
    return entry.get("data") or {}


def _visible(ctx: LivePrivacyContext, member_key: Any) -> bool:
    return bool(member_key) and str(member_key) not in ctx.hidden_keys


def _ranked(key: str, label: str, count: Any, extra: str = "") -> Candidate:
    row: dict[str, Any] = {"rank": 0, "label": label, "value": int(count)}
    if extra:
        row["extra"] = extra
    return Candidate(key=key, label=label, count=int(count), extra=extra, row=row)


def _explained(
    payload: Mapping[str, Any], ctx: LivePrivacyContext, found: list[Candidate]
) -> list[Candidate]:
    """Add what a word means in this group, and move words the AI found too ordinary to the end."""
    out: list[Candidate] = []
    for c in found:
        told = meaning_of(payload, ctx, c.key)
        extra = "，".join(x for x in (c.extra, told) if x)
        out.append(replace(c, extra=extra, row={**c.row, "note": told}) if told else c)
    return sorted(out, key=lambda c: too_ordinary(payload, c.key))


def ai_filtered(payload: Mapping[str, Any], module_id: str) -> list[str]:
    """Blocks of a chapter that the AI's judgement took something out of."""
    if module_id == "topics-words":
        cloud = metric_data(payload, "word.overview").get("cloud") or []
        return ["words"] if any(too_ordinary(payload, str(w.get("term"))) for w in cloud) else []
    if module_id == "memes-repeats":
        hot = metric_data(payload, "meme.overview").get("hot") or []
        return ["phrases"] if any(too_ordinary(payload, str(m.get("text"))) for m in hot) else []
    return []


def _sticker(raw: Mapping[str, Any], pictures: Mapping[str, str]) -> Candidate:
    md5 = str(raw["md5"]).lower()
    count = int(raw.get("count", 0))
    row = {"md5": md5, "count": count, "dataUri": pictures.get(md5)}
    extra = ""
    if raw.get("unique_users"):
        row["uniqueUsers"] = int(raw["unique_users"])
        extra = f"{row['uniqueUsers']} 人用过"
    return Candidate(key=md5, label="", count=count, extra=extra, md5=md5, row=row)


# --- Whole group ---------------------------------------------------------------------------


def speakers(payload: Mapping[str, Any], ctx: LivePrivacyContext) -> list[Candidate]:
    out: list[Candidate] = []
    for p in metric_data(payload, "person.profiles").get("profiles") or []:
        if not _visible(ctx, p.get("member_key")):
            continue
        raw_title = str(p["latest_title"]) if p.get("latest_title") else None
        title = None if ctx.anonymous_mode else resolve_safe_share_title(ctx, raw_title)
        mk = str(p["member_key"])
        extra = f"{p.get('active_days', 0)} 天说过话" + (f" · {title}" if title else "")
        name = resolve_safe_share_name(ctx, mk)
        out.append(_ranked(mk, name, p["valid_message_count"], extra))
    return out[: _LIMITS["group-overview", "speakers"]]


def words(payload: Mapping[str, Any], ctx: LivePrivacyContext) -> list[Candidate]:
    cloud = metric_data(payload, "word.overview").get("cloud") or []
    found = [
        _ranked(str(w["term"]), str(w["term"]), w["doc_freq"], f"{w.get('unique_users', 0)} 人说过")
        for w in cloud
        if not contains_sensitive_share_term(str(w.get("term", "")), ctx)
    ]
    return _explained(payload, ctx, found)[: _LIMITS["topics-words", "words"]]


def rising_words(payload: Mapping[str, Any], ctx: LivePrivacyContext) -> list[Candidate]:
    """Words gaining between the last two months, or the last two weeks of a short record."""
    trends = metric_data(payload, "topic.trends")
    by_month = (trends.get("monthly") or {}).get("rising") or []
    rows = by_month or (trends.get("weekly") or {}).get("rising") or []
    found = [
        Candidate(
            key=str(r["term"]),
            label=str(r["term"]),
            count=int(r.get("curr_doc_freq", 0)),
            extra=f"之前 {int(r.get('prev_doc_freq', 0))} 条",
            row={"label": str(r["term"]), "delta": float(r.get("delta_rate", 0.0))},
        )
        for r in rows
        if not contains_sensitive_share_term(str(r.get("term", "")), ctx)
    ]
    ranked = sorted(found, key=lambda c: too_ordinary(payload, c.key))
    return ranked[: _LIMITS["topics-words", "rising"]]


def phrases(payload: Mapping[str, Any], ctx: LivePrivacyContext) -> list[Candidate]:
    out: list[Candidate] = []
    for item in metric_data(payload, "meme.overview").get("hot") or []:
        text = str(item.get("text", "")).strip()
        if not text or len(text) > _MAX_SHORT_MEME_LEN or contains_sensitive_share_term(text, ctx):
            continue
        label = sanitize_share_text(text, ctx)
        out.append(_ranked(text, label, item["count"], f"{item.get('unique_users', 0)} 人说过"))
    return _explained(payload, ctx, out)[: _LIMITS["memes-repeats", "phrases"]]


def _opening(text: str) -> str:
    """A short text as it is, a longer one as its first half."""
    if len(text) <= _MAX_SHORT_MEME_LEN:
        return text
    half = text[: min((len(text) + 1) // 2, _MAX_OPENING_LEN)]
    # Never end between the parts of a combined emoji.
    return half.rstrip(" \u200d") + "…"


def repeat_chains(
    payload: Mapping[str, Any], ctx: LivePrivacyContext, *, allow_quotes: bool
) -> list[Candidate]:
    """Longest repeat chains. Chains whose text must not be shared are left out."""
    if not allow_quotes:
        return []
    repeat = metric_data(payload, "meme.overview").get("repeat") or {}
    out: list[Candidate] = []
    for idx, chain in enumerate(repeat.get("top_chains") or [], start=1):
        text = " ".join(str(chain.get("text", "")).split())
        if not text or contains_sensitive_share_term(text, ctx):
            continue
        length, people = int(chain.get("length", 0)), int(chain.get("unique_users", 0))
        # Names are masked in the whole text first: a cut could hide one from the filter.
        label = _opening(sanitize_share_text(text, ctx))
        out.append(
            Candidate(
                key=f"{chain.get('start_ts_ms', idx)}-{length}",
                label=label,
                count=length,
                extra=f"{people} 个人接了 {length} 条",
                row={"text": label, "length": length, "uniqueUsers": people},
            )
        )
    return out[: _LIMITS["memes-repeats", "chains"]]


def group_stickers(
    payload: Mapping[str, Any], pictures: Mapping[str, str] | None = None
) -> list[Candidate]:
    pack = metric_data(payload, "emote.overview").get("pack") or {}
    rows = (pack.get("top_stickers") or [])[: _LIMITS["emotes-stickers", "stickers"]]
    out = [_sticker(st, pictures or {}) for st in rows if st.get("md5")]
    for idx, c in enumerate(out, start=1):
        c.row["rank"] = idx
    return out


def group_emojis(payload: Mapping[str, Any]) -> list[Candidate]:
    emoji = metric_data(payload, "emote.overview").get("emoji") or {}
    rows = (emoji.get("top_emojis") or [])[: _LIMITS["emotes-stickers", "emojis"]]
    return [_ranked(str(e["cluster"]), str(e["cluster"]), e["count"]) for e in rows]


def pairs(payload: Mapping[str, Any], ctx: LivePrivacyContext) -> list[Candidate]:
    out: list[Candidate] = []
    for p in metric_data(payload, "social.interactions").get("top_mutual_pairs") or []:
        a, b = str(p.get("member_a", "")), str(p.get("member_b", ""))
        if not _visible(ctx, a) or not _visible(ctx, b):
            continue
        name = f"{resolve_safe_share_name(ctx, a)} × {resolve_safe_share_name(ctx, b)}"
        extra = f"前者主动 {p['a_to_b']} 次，后者主动 {p['b_to_a']} 次"
        pair = _ranked(f"{a}|{b}", name, p["total"], extra)
        told = words_for(payload, ctx, "pair", "|".join(sorted((a, b))))
        if told is not None:
            pair.row["note"] = told["title"] or told["quip"]
        out.append(pair)
    return out[: _LIMITS["social-network", "pairs"]]


def moments(
    payload: Mapping[str, Any], ctx: LivePrivacyContext, *, allow_quotes: bool = True
) -> list[Candidate]:
    """Busy conversations, best first: as the AI judged them, then by how busy they were."""
    composite = payload.get("composite") or {}
    with_year = spans_years(payload)
    out: list[Candidate] = []
    for ev in (composite.get("events") or {}).get("items") or []:
        when = str(ev.get("time_label", ""))
        talk = f"{ev.get('unique_speakers', 0)} 个人聊了 {ev.get('message_count', 0)} 条"
        summary = f"{day_text(ev.get('time_label'), with_year=with_year)}{when[10:]}，{talk}"
        key = str(ev.get("event_id") or when)
        out.append(_moment(payload, ctx, key, ev, summary, allow_quotes))
    spans = [span for c in out if (span := moment_span(c.key)) is not None]
    alone = not out
    for hl in (composite.get("highlights") or {}).get("items") or []:
        key = str(hl.get("candidate_id") or hl.get("summary"))
        span = moment_span(key)
        if span is not None and any(lo < span[1] and span[0] < hi for lo, hi in spans):
            continue  # the same conversation is already there as a busy moment
        if not alone and words_for(payload, ctx, "moment", moment_target(key)) is None:
            continue
        summary = "，".join(str(hl.get("summary", "")).split(" · ")[:2])
        if hl.get("time_label"):
            when = str(hl["time_label"])
            summary = f"{day_text(when, with_year=with_year)}{when[10:]}，{summary}"
        out.append(_moment(payload, ctx, key, hl, summary, allow_quotes))
    # Unread moments sit between the good and the dull ones.
    out.sort(key=lambda c: -(score_of(payload, moment_target(c.key)) or 3))
    return out[: _LIMITS["events-highlights", "moments"]]


def _moment(
    payload: Mapping[str, Any],
    ctx: LivePrivacyContext,
    key: str,
    raw: Mapping[str, Any],
    summary: str,
    allow_quotes: bool,
) -> Candidate:
    told = words_for(payload, ctx, "moment", moment_target(key), quotes=allow_quotes)
    title = sanitize_share_text(event_title(str(raw.get("title", ""))), ctx)
    row: dict[str, Any] = {"badge": "热闹时刻", "title": title, "summary": summary, "quotes": []}
    if told is not None:
        if raw.get("title") != event_title(str(raw.get("title", ""))):
            title = told["title"]  # a name typed by the user stays
        row |= {**told, "title": title, "ai": True}
    return Candidate(
        key=key, label=title, count=int(raw.get("message_count", 0)), extra=summary, row=row
    )


def revivals(payload: Mapping[str, Any], ctx: LivePrivacyContext) -> list[Candidate]:
    return [
        _ranked(
            str(r["member_key"]), resolve_safe_share_name(ctx, str(r["member_key"])), r["count"]
        )
        for r in metric_data(payload, "life.activity").get("revival_leaders") or []
        if _visible(ctx, r.get("member_key"))
    ][: _LIMITS["group-records", "revivals"]]


# --- One member ----------------------------------------------------------------------------


def personal_page_members(
    payload: Mapping[str, Any], ctx: LivePrivacyContext, *, enabled: bool
) -> list[str]:
    """Members who get a personal page, in profile order. Never hidden members or bots."""
    if not enabled or ctx.anonymous_mode:
        return []
    bots = {str(m.member_key) for m in ctx.effective_members if m.is_bot_confirmed}
    profiles = metric_data(payload, "person.profiles").get("profiles") or []
    keys = [str(p.get("member_key", "")) for p in profiles]
    return [mk for mk in keys if _visible(ctx, mk) and mk not in bots]


def _personal_raw(payload: Mapping[str, Any], member_key: str) -> Mapping[str, Any]:
    return (payload.get("personal_raw") or {}).get(member_key) or {}


def personal_words(
    payload: Mapping[str, Any], ctx: LivePrivacyContext, member_key: str
) -> list[Candidate]:
    members = metric_data(payload, "word.habit").get("members") or []
    mine: Mapping[str, Any] = next(
        (m for m in members if str(m.get("member_key", "")) == member_key), {}
    )
    return [
        _ranked(str(t["term"]), str(t["term"]), t.get("member_tf", 0))
        for t in mine.get("terms") or []
        if not contains_sensitive_share_term(str(t.get("term", "")), ctx)
    ][: _LIMITS["personal-vocab", "words"]]


def personal_stickers(
    payload: Mapping[str, Any], member_key: str, pictures: Mapping[str, str] | None = None
) -> list[Candidate]:
    rows = _personal_raw(payload, member_key).get("top_stickers") or []
    limit = _LIMITS["personal-emotes", "stickers"]
    return [_sticker(st, pictures or {}) for st in rows[:limit] if st.get("md5")]


def personal_emojis(payload: Mapping[str, Any], member_key: str) -> list[Candidate]:
    rows = _personal_raw(payload, member_key).get("top_emojis") or []
    limit = _LIMITS["personal-emotes", "emojis"]
    return [_ranked(str(e["cluster"]), str(e["cluster"]), e["count"]) for e in rows[:limit]]


def personal_partners(
    payload: Mapping[str, Any], ctx: LivePrivacyContext
) -> dict[str, list[Candidate]]:
    """Who each member talks with most, from every interaction rather than the group's top pairs."""
    bots = {str(m.member_key) for m in ctx.effective_members if m.is_bot_confirmed}
    layers = metric_data(payload, "social.network").get("layers") or {}
    edges = [(e.get("source"), e.get("target"), e.get("weight")) for e in layers.get("merged", [])]
    if not edges:
        directed = metric_data(payload, "social.interactions").get("top_directed_pairs") or []
        edges = [(d.get("from_member"), d.get("to_member"), d.get("count")) for d in directed]

    counts: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for source, target, weight in edges:
        if source == target or not _visible(ctx, source) or not _visible(ctx, target):
            continue
        a, b = str(source), str(target)
        if a in bots or b in bots:
            continue
        counts[a][b][0] += int(weight or 0)
        counts[b][a][1] += int(weight or 0)

    limit = _LIMITS["personal-partners", "partners"]
    return {
        mk: [
            _ranked(
                other,
                resolve_safe_share_name(ctx, other),
                sent + received,
                f"主动 {sent} 次，收到 {received} 次",
            )
            for other, (sent, received) in sorted(
                partners.items(), key=lambda kv: (-sum(kv[1]), kv[0])
            )[:limit]
        ]
        for mk, partners in counts.items()
    }


# --- Pictures ------------------------------------------------------------------------------


def pictures_on_show(
    group: Iterable[Candidate], by_member: Iterable[Iterable[Candidate]]
) -> list[str]:
    """MD5s to embed, most important first.

    Members take turns: everyone's favourite comes before anyone's second, so a tight size limit
    costs each of them a little instead of leaving the last ones without any picture.
    """
    turns = zip_longest(*by_member)
    shown = [*group, *(c for turn in turns for c in turn if c is not None)]
    return list(dict.fromkeys(c.md5 for c in shown if c.md5))
