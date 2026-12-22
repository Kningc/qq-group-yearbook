"""Group perspective scene card & poster summary builders for ShareRedactor."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.domain.enums import EvidenceTier
from app.domain.recap_models import RecapModuleConfig
from app.recap.privacy_guard import (
    LivePrivacyContext,
    contains_sensitive_share_term,
    resolve_safe_share_name,
    resolve_safe_share_title,
    sanitize_share_text,
)
from app.recap.wording import (
    EMOTE_KINDS,
    SEGMENT_TEXT,
    day_text,
    event_title,
    hour_text,
    number_text,
    spans_years,
)

_MAX_SHORT_MEME_LEN = 12


def _safe_name(ctx: LivePrivacyContext, mk: str) -> str:
    return resolve_safe_share_name(ctx, mk)


def _visible_member(ctx: LivePrivacyContext, mk: str) -> bool:
    return bool(mk) and mk not in ctx.hidden_keys


def build_group_card(
    *,
    mod: RecapModuleConfig,
    title: str,
    subtitle: str,
    note: str,
    ai_copy: str,
    epilogue_text: str,
    payload: Mapping[str, Any],
    privacy_ctx: LivePrivacyContext,
    embedded_assets: Mapping[str, str],
    selected_pins: list[dict[str, Any]],
    allow_selected_quotes: bool,
) -> dict[str, Any] | None:
    """Build a single privacy-safe group scene card for the given plan module."""
    metrics = payload.get("metrics") or {}
    composite = payload.get("composite") or {}
    with_year = spans_years(payload)
    base: dict[str, Any] = {
        "id": mod.id,
        "title": title,
        "subtitle": subtitle,
        "note": note,
        "aiCopy": ai_copy,
        "availability": mod.availability.value,
        "evidenceTier": EvidenceTier.RECORDED_FACT.value,
    }

    if mod.id == "group-overview":
        ov = (metrics.get("group.overview") or {}).get("data") or {}
        funnel = ov.get("funnel") or {}
        pr = (metrics.get("person.profiles") or {}).get("data") or {}
        visible_profs = [
            p
            for p in (pr.get("profiles") or [])
            if _visible_member(privacy_ctx, str(p.get("member_key", "")))
        ]
        top_speakers = [
            {
                "rank": idx,
                "label": _safe_name(privacy_ctx, str(p["member_key"])),
                "value": int(p["valid_message_count"]),
                "extra": (
                    f"{p['active_days']} 天说过话"
                    + (
                        f" · {safe_t}"
                        if (
                            not privacy_ctx.anonymous_mode
                            and (
                                safe_t := resolve_safe_share_title(
                                    privacy_ctx,
                                    str(p["latest_title"]) if p.get("latest_title") else None,
                                )
                            )
                        )
                        else ""
                    )
                ),
            }
            for idx, p in enumerate(visible_profs[:8], start=1)
        ]
        return {
            **base,
            "kind": "overview",
            "summaryText": (
                f"{ov.get('span_calendar_days', 0)} 天里，"
                f"有 {ov.get('active_days', 0)} 天群里有人说话。"
            ),
            "kpis": [
                {"label": "消息", "value": f"{funnel.get('valid_message_count', 0):,} 条"},
                {"label": "说过话的人", "value": f"{ov.get('speaker_count', 0)} 位"},
                {
                    "label": "平均每天",
                    "value": f"{number_text(ov.get('avg_per_calendar_day'))} 条",
                },
            ],
            "rankings": top_speakers,
            "disclaimer": "只数得到说过话的人，一直潜水的群友不在内。",
        }

    if mod.id == "time-rhythm":
        rh = (metrics.get("time.rhythm") or {}).get("data") or {}
        dl = (metrics.get("time.daily") or {}).get("data") or {}
        seg = (metrics.get("time.segmentation") or {}).get("data") or {}
        b_day = dl.get("busiest_day") or {}
        night_pct = round(
            float((rh.get("periods") or {}).get("night", {}).get("share", 0)) * 100, 1
        )
        weekend_pct = round(float((rh.get("weekend") or {}).get("weekend_share", 0)) * 100, 1)
        calendar = dl.get("calendar") or []
        return {
            **base,
            "kind": "time_rhythm",
            "summaryText": (
                f"{hour_text(int(rh.get('peak_hour', 0)))}多最热闹。"
                + (
                    f"消息最多的一天是 {day_text(b_day['date'], with_year=with_year)}，"
                    f"一共 {b_day.get('count', 0):,} 条。"
                    if b_day.get("date")
                    else ""
                )
            ),
            "kpis": [
                {"label": "凌晨发的消息（0–6 点）", "value": f"{night_pct}%"},
                {"label": "周末发的消息", "value": f"{weekend_pct}%"},
            ],
            "series": [
                {"label": f"{h:02d}时", "value": int(v)}
                for h, v in enumerate(rh.get("hourly") or [])
            ],
            "heatmap24x7": rh.get("heatmap_24x7") or [],
            "dailySeries": [
                {"label": str(row["date"]), "value": int(row["count"])} for row in calendar
            ],
            "segments": [
                {
                    "labelZh": SEGMENT_TEXT.get(
                        str(s.get("label_zh", "")), str(s.get("label_zh", ""))
                    ),
                    "startDate": str(s.get("start_date", "")),
                    "endDate": str(s.get("end_date", "")),
                    "avgDaily": float(s.get("avg_daily_messages", 0.0)),
                }
                for s in (seg.get("segments") or [])[:6]
            ],
        }

    if mod.id == "topics-words":
        wd = (metrics.get("word.overview") or {}).get("data") or {}
        tp = (metrics.get("topic.trends") or {}).get("data") or {}
        cloud = [
            {
                "rank": idx,
                "label": str(item["term"]),
                "value": int(item["doc_freq"]),
                "extra": f"{item.get('unique_users', 0)} 人说过",
            }
            for idx, item in enumerate(
                [
                    w
                    for w in (wd.get("cloud") or [])
                    if not contains_sensitive_share_term(str(w.get("term", "")), privacy_ctx)
                ][:15],
                start=1,
            )
        ]
        rising = [
            {"label": str(r.get("term", "")), "delta": float(r.get("delta_rate", 0.0))}
            for r in (tp.get("rising") or [])
            if not contains_sensitive_share_term(str(r.get("term", "")), privacy_ctx)
        ][:6]
        return {
            **base,
            "kind": "topics",
            "summaryText": (
                f"被提到最多的是「{cloud[0]['label']}」，有 {cloud[0]['value']:,} 条消息说到它。"
                if cloud
                else "这段时间没有特别突出的词。"
            ),
            "rankings": cloud,
            "risingTerms": rising,
        }

    if mod.id == "memes-repeats":
        mm = (metrics.get("meme.overview") or {}).get("data") or {}
        rep = mm.get("repeat") or {}
        hot_memes: list[dict[str, Any]] = []
        for item in mm.get("hot") or []:
            raw_txt = str(item.get("text", "")).strip()
            if (
                not raw_txt
                or len(raw_txt) > _MAX_SHORT_MEME_LEN
                or contains_sensitive_share_term(raw_txt, privacy_ctx)
            ):
                continue
            hot_memes.append(
                {
                    "rank": len(hot_memes) + 1,
                    "label": sanitize_share_text(raw_txt, privacy_ctx),
                    "value": int(item["count"]),
                    "extra": f"{item.get('unique_users', 0)} 人说过",
                }
            )
            if len(hot_memes) >= 10:
                break

        # Never leak unselected full sentences, accounts, or hidden member names in repeat chains!
        chains: list[dict[str, Any]] = []
        for idx, c in enumerate((rep.get("top_chains") or [])[:6], start=1):
            raw_txt = str(c.get("text", "")).strip()
            length = int(c.get("length", 0))
            uniq_users = int(c.get("unique_users", 0))
            if (
                not allow_selected_quotes
                or len(raw_txt) > _MAX_SHORT_MEME_LEN
                or contains_sensitive_share_term(raw_txt, privacy_ctx)
            ):
                safe_label = f"第 {idx} 长的接龙（原话没有放出来）"
            else:
                safe_label = sanitize_share_text(raw_txt, privacy_ctx)
            chains.append({"text": safe_label, "length": length, "uniqueUsers": uniq_users})

        return {
            **base,
            "kind": "memes",
            "summaryText": (
                f"大家一起复读了 {rep.get('chain_count', 0)} 回，"
                f"最长的一回连着 {rep.get('longest_chain', 0)} 条。"
                if rep.get("chain_count")
                else "这段时间没有出现多人复读。"
            ),
            "rankings": hot_memes,
            "repeatChains": chains,
        }

    if mod.id == "emotes-stickers":
        em = (metrics.get("emote.overview") or {}).get("data") or {}
        pack = em.get("pack") or {}
        stickers = [
            {
                "rank": int(st["rank"]),
                "md5": str(st["md5"]).lower(),
                "count": int(st["count"]),
                "uniqueUsers": int(st.get("unique_users", 0)),
                "dataUri": embedded_assets.get(str(st["md5"]).lower()),
            }
            for st in (pack.get("top_stickers") or [])[:12]
        ]
        top_emojis = [
            {
                "rank": int(item["rank"]),
                "label": str(item["cluster"]),
                "value": int(item["count"]),
            }
            for item in ((em.get("emoji") or {}).get("top_emojis") or [])[:8]
        ]
        # Never explain why an image is missing: local-disk details stay out of shared reports.
        fact_note = (
            "没有图片的表情包只写次数，不影响名次。"
            if any(not st["dataUri"] for st in stickers)
            else None
        )
        return {
            **base,
            "kind": "sticker_wall",
            "summaryText": (
                f"一共发了 {em.get('total_emote_count', 0):,} 个表情，"
                f"其中表情包有 {pack.get('unique_md5_count', 0):,} 种。"
            ),
            "kpis": [
                {"label": label, "value": f"{em[key]:,}"}
                for label, key in EMOTE_KINDS
                if em.get(key)
            ],
            "stickers": stickers,
            "rankings": top_emojis,
            "disclaimer": fact_note,
        }

    if mod.id == "social-network":
        sc = (metrics.get("social.interactions") or {}).get("data") or {}
        net = (metrics.get("social.network") or {}).get("data") or {}
        part = sc.get("partition") or {}
        communities = int((net.get("summary") or {}).get("community_count", 0))
        visible_pairs = [
            p
            for p in (sc.get("top_mutual_pairs") or [])
            if _visible_member(privacy_ctx, str(p.get("member_a", "")))
            and _visible_member(privacy_ctx, str(p.get("member_b", "")))
        ]
        top_pairs = [
            {
                "rank": idx,
                "label": (
                    f"{_safe_name(privacy_ctx, str(p['member_a']))} × "
                    f"{_safe_name(privacy_ctx, str(p['member_b']))}"
                ),
                "value": int(p["total"]),
                "extra": f"前者主动 {p['a_to_b']} 次，后者主动 {p['b_to_a']} 次",
            }
            for idx, p in enumerate(visible_pairs[:10], start=1)
        ]
        return {
            **base,
            "kind": "social",
            "summaryText": (
                f"群友之间互相 @ 和引用回复了 {part.get('human_only', 0):,} 次。"
                + (
                    f"从谁常和谁说话来看，大致有 {communities} 个小圈子。"
                    if communities > 1
                    else ""
                )
            ),
            "kpis": (
                [
                    {"label": "群友之间", "value": f"{part.get('human_only', 0):,} 次"},
                    {"label": "和机器人", "value": f"{part.get('bot_human', 0):,} 次"},
                ]
                if part.get("bot_human")
                else []
            ),
            "rankings": top_pairs,
        }

    if mod.id == "events-highlights":
        ev_list = (composite.get("events") or {}).get("items") or []
        hl_list = (composite.get("highlights") or {}).get("items") or []
        items: list[dict[str, Any]] = [
            {
                "badge": "收藏",
                "title": p["title"],
                "summary": p["summary"],
                "quotes": p["quotes"],
            }
            for p in selected_pins
        ]
        for ev in ev_list[:5]:
            items.append(
                {
                    "badge": "热闹时刻",
                    "title": sanitize_share_text(
                        event_title(str(ev.get("title", ""))), privacy_ctx
                    ),
                    "summary": (
                        f"{day_text(ev.get('time_label'), with_year=with_year)}"
                        f"{str(ev.get('time_label', ''))[10:]}，"
                        f"{ev.get('unique_speakers', 0)} 个人聊了 {ev.get('message_count', 0)} 条"
                    ),
                    "quotes": [],
                }
            )
        if not items:
            for hl in hl_list[:5]:
                items.append(
                    {
                        "badge": "热闹时刻",
                        "title": sanitize_share_text(
                            event_title(str(hl.get("title", ""))), privacy_ctx
                        ),
                        "summary": "，".join(str(hl.get("summary", "")).split(" · ")[:2]),
                        "quotes": [],
                    }
                )
        items = items[:8]
        saved = min(len(selected_pins), len(items))
        busy = len(items) - saved
        found = "，".join(
            text
            for count, text in (
                (saved, f"{saved} 个收藏的片段"),
                (busy, f"{busy} 次特别热闹的聊天"),
            )
            if count
        )
        return {
            **base,
            "kind": "highlights",
            "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
            "summaryText": f"{found}。" if found else "这段时间没有特别热闹的聊天。",
            "highlights": items,
        }

    if mod.id == "group-records":
        rec = (metrics.get("rec.records") or {}).get("data") or {}
        life = (metrics.get("life.activity") or {}).get("data") or {}
        longest = rec.get("longest_message") or {}
        longest_mk = str(longest.get("member_key", ""))
        longest_author = (
            _safe_name(privacy_ctx, longest_mk)
            if _visible_member(privacy_ctx, longest_mk)
            else "一位群友"
        )
        b_min = rec.get("busiest_minute") or {}
        burst = rec.get("image_burst") or {}
        revivals = [
            {
                "rank": idx,
                "label": _safe_name(privacy_ctx, str(r["member_key"])),
                "value": int(r["count"]),
            }
            for idx, r in enumerate(
                [
                    item
                    for item in (life.get("revival_leaders") or [])
                    if _visible_member(privacy_ctx, str(item.get("member_key", "")))
                ][:6],
                start=1,
            )
        ]
        return {
            **base,
            "kind": "records",
            "summaryText": (
                f"最长的一条消息有 {longest.get('char_count', 0):,} 个字，来自{longest_author}。"
            ),
            "kpis": [
                {"label": "一分钟里最多", "value": f"{b_min.get('count', 0)} 条"},
                {
                    "label": "连着发图最多",
                    "value": f"{burst.get('max_consecutive_messages', 0)} 条",
                },
                {
                    "label": "最久没人说话",
                    "value": f"{number_text(life.get('longest_silence_hours'))} 小时",
                },
            ],
            "rankings": revivals,
        }

    if mod.id == "annual-comparison":
        rh = (metrics.get("time.rhythm") or {}).get("data") or {}
        monthly = rh.get("monthly") or []
        top = max(monthly, key=lambda m: int(m["count"]), default=None)
        return {
            **base,
            "kind": "annual",
            "summaryText": (
                f"聊得最多的是 {top['month'][:4]} 年 {int(top['month'][5:7])} 月，"
                f"有 {int(top['count']):,} 条消息。"
                if top
                else "每个月的消息数。"
            ),
            "series": [{"label": str(m["month"]), "value": int(m["count"])} for m in monthly],
        }

    if mod.id == "epilogue":
        return {
            **base,
            "kind": "epilogue",
            "summaryText": epilogue_text or "谢谢每一位说过话的群友，我们接着聊。",
        }

    return None
