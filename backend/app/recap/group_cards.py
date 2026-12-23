"""Group perspective scene cards for ShareRedactor."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.domain.enums import EvidenceTier
from app.domain.recap_models import RecapModuleConfig
from app.recap import pools
from app.recap.ai_words import words_for
from app.recap.blocks import Candidate, CardBlocks
from app.recap.pools import metric_data
from app.recap.privacy_guard import LivePrivacyContext, resolve_safe_share_name
from app.recap.wording import (
    EMOTE_KINDS,
    SEGMENT_TEXT,
    day_text,
    hour_text,
    number_text,
    quoted_terms,
    spans_years,
)

MAX_HIGHLIGHTS = 8


def _words_lead(blocks: CardBlocks, pool: list[Candidate]) -> str:
    """Name the top word only while the user keeps it in the report."""
    if not pool:
        return "这段时间没有特别突出的词。"
    kept = blocks.preferred("words", pool)
    if not kept:
        return ""
    top = max(pool, key=lambda c: c.count)
    if kept[0] is top:
        return f"被提到最多的是「{top.label}」，有 {top.count:,} 条消息说到它。"
    return f"群里常提到{quoted_terms(c.label for c in kept[:3])}。"


def build_group_card(
    *,
    mod: RecapModuleConfig,
    blocks: CardBlocks,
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
    """Build one privacy-safe chapter from the parts the user left switched on."""
    with_year = spans_years(payload)
    base: dict[str, Any] = {
        "id": mod.id,
        "title": title,
        "subtitle": subtitle,
        "note": note,
        "aiCopy": ai_copy,
        "availability": mod.availability.value,
        "evidenceTier": EvidenceTier.RECORDED_FACT.value,
        "picked": sorted({*blocks.picked_ids(), *pools.ai_filtered(payload, mod.id)}),
    }

    def lead(text: str) -> str:
        return text if blocks.on("lead") else ""

    def part(block_id: str, rows: list[Any]) -> list[Any]:
        return rows if blocks.on(block_id) else []

    if mod.id == "group-overview":
        ov = metric_data(payload, "group.overview")
        funnel = ov.get("funnel") or {}
        return {
            **base,
            "kind": "overview",
            "story": (
                words_for(payload, privacy_ctx, "overview", "group") if blocks.on("story") else None
            ),
            "summaryText": lead(
                f"{ov.get('span_calendar_days', 0)} 天里，"
                f"有 {ov.get('active_days', 0)} 天群里有人说话。"
            ),
            "kpis": part(
                "numbers",
                [
                    {"label": "消息", "value": f"{funnel.get('valid_message_count', 0):,} 条"},
                    {"label": "说过话的人", "value": f"{ov.get('speaker_count', 0)} 位"},
                    {
                        "label": "平均每天",
                        "value": f"{number_text(ov.get('avg_per_calendar_day'))} 条",
                    },
                ],
            ),
            "rankings": blocks.rows("speakers", pools.speakers(payload, privacy_ctx)),
            "disclaimer": (
                "只数得到说过话的人，一直潜水的群友不在内。" if blocks.on("numbers") else None
            ),
        }

    if mod.id == "time-rhythm":
        rh = metric_data(payload, "time.rhythm")
        dl = metric_data(payload, "time.daily")
        seg = metric_data(payload, "time.segmentation")
        b_day = dl.get("busiest_day") or {}
        night_pct = round(
            float((rh.get("periods") or {}).get("night", {}).get("share", 0)) * 100, 1
        )
        weekend_pct = round(float((rh.get("weekend") or {}).get("weekend_share", 0)) * 100, 1)
        calendar = dl.get("calendar") or []
        return {
            **base,
            "kind": "time_rhythm",
            "summaryText": lead(
                f"{hour_text(int(rh.get('peak_hour', 0)))}多最热闹。"
                + (
                    f"消息最多的一天是 {day_text(b_day['date'], with_year=with_year)}，"
                    f"一共 {b_day.get('count', 0):,} 条。"
                    if b_day.get("date")
                    else ""
                )
            ),
            "kpis": part(
                "numbers",
                [
                    {"label": "凌晨发的消息（0–6 点）", "value": f"{night_pct}%"},
                    {"label": "周末发的消息", "value": f"{weekend_pct}%"},
                ],
            ),
            "series": part(
                "hourly",
                [
                    {"label": f"{h:02d}时", "value": int(v)}
                    for h, v in enumerate(rh.get("hourly") or [])
                ],
            ),
            "heatmap24x7": part("heatmap", rh.get("heatmap_24x7") or []),
            "dailySeries": part(
                "daily",
                [{"label": str(row["date"]), "value": int(row["count"])} for row in calendar],
            ),
            "segments": part(
                "segments",
                [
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
            ),
        }

    if mod.id == "topics-words":
        word_pool = pools.words(payload, privacy_ctx)
        return {
            **base,
            "kind": "topics",
            "summaryText": lead(_words_lead(blocks, word_pool)),
            "rankings": blocks.rows("words", word_pool),
            "risingTerms": blocks.rows("rising", pools.rising_words(payload, privacy_ctx)),
        }

    if mod.id == "memes-repeats":
        rep = metric_data(payload, "meme.overview").get("repeat") or {}
        chain_pool = pools.repeat_chains(payload, privacy_ctx, allow_quotes=allow_selected_quotes)
        return {
            **base,
            "kind": "memes",
            "summaryText": lead(
                f"大家一起复读了 {rep.get('chain_count', 0)} 回，"
                f"最长的一回连着 {rep.get('longest_chain', 0)} 条。"
                if rep.get("chain_count")
                else "这段时间没有出现多人复读。"
            ),
            "rankings": blocks.rows("phrases", pools.phrases(payload, privacy_ctx)),
            "repeatChains": blocks.rows("chains", chain_pool),
        }

    if mod.id == "emotes-stickers":
        em = metric_data(payload, "emote.overview")
        pack = em.get("pack") or {}
        stickers = blocks.rows("stickers", pools.group_stickers(payload, embedded_assets))
        # Never explain why an image is missing: local-disk details stay out of shared reports.
        fact_note = (
            "没有图片的表情包只写次数，不影响名次。"
            if any(not st["dataUri"] for st in stickers)
            else None
        )
        return {
            **base,
            "kind": "sticker_wall",
            "summaryText": lead(
                f"一共发了 {em.get('total_emote_count', 0):,} 个表情，"
                f"其中表情包有 {pack.get('unique_md5_count', 0):,} 种。"
            ),
            "kpis": part(
                "numbers",
                [
                    {"label": label, "value": f"{em[key]:,}"}
                    for label, key in EMOTE_KINDS
                    if em.get(key)
                ],
            ),
            "stickers": stickers,
            "rankings": blocks.rows("emojis", pools.group_emojis(payload)),
            "disclaimer": fact_note,
        }

    if mod.id == "social-network":
        part_counts = metric_data(payload, "social.interactions").get("partition") or {}
        net = metric_data(payload, "social.network")
        communities = int((net.get("summary") or {}).get("community_count", 0))
        human, bot = part_counts.get("human_only", 0), part_counts.get("bot_human", 0)
        return {
            **base,
            "kind": "social",
            "summaryText": lead(
                f"群友之间互相 @ 和引用回复了 {human:,} 次。"
                + (
                    f"从谁常和谁说话来看，大致有 {communities} 个小圈子。"
                    if communities > 1
                    else ""
                )
            ),
            "kpis": part(
                "numbers",
                [
                    {"label": "群友之间", "value": f"{human:,} 次"},
                    {"label": "和机器人", "value": f"{bot:,} 次"},
                ]
                if bot
                else [],
            ),
            "rankings": blocks.rows("pairs", pools.pairs(payload, privacy_ctx)),
        }

    if mod.id == "events-highlights":
        saved = [
            {"badge": "收藏", **{k: v for k, v in p.items() if k not in {"pinId", "sourceType"}}}
            for p in selected_pins
        ]
        moment_pool = pools.moments(payload, privacy_ctx, allow_quotes=allow_selected_quotes)
        busy = blocks.rows("moments", moment_pool)
        if not blocks.picked("moments"):
            busy = busy[: max(0, MAX_HIGHLIGHTS - len(saved))]
        found = "，".join(
            text
            for count, text in (
                (len(saved), f"{len(saved)} 个收藏的片段"),
                (len(busy), f"{len(busy)} 次特别热闹的聊天"),
            )
            if count
        )
        quiet = "" if moment_pool else "这段时间没有特别热闹的聊天。"
        return {
            **base,
            "kind": "highlights",
            "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
            "summaryText": lead(f"{found}。" if found else quiet),
            "highlights": [*saved, *busy],
        }

    if mod.id == "group-records":
        rec = metric_data(payload, "rec.records")
        life = metric_data(payload, "life.activity")
        longest = rec.get("longest_message") or {}
        longest_mk = str(longest.get("member_key", ""))
        longest_author = (
            resolve_safe_share_name(privacy_ctx, longest_mk)
            if longest_mk and longest_mk not in privacy_ctx.hidden_keys
            else "一位群友"
        )
        b_min = rec.get("busiest_minute") or {}
        burst = rec.get("image_burst") or {}
        return {
            **base,
            "kind": "records",
            "summaryText": lead(
                f"最长的一条消息有 {longest.get('char_count', 0):,} 个字，来自{longest_author}。"
            ),
            "kpis": part(
                "numbers",
                [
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
            ),
            "rankings": blocks.rows("revivals", pools.revivals(payload, privacy_ctx)),
        }

    if mod.id == "annual-comparison":
        monthly = metric_data(payload, "time.rhythm").get("monthly") or []
        top = max(monthly, key=lambda m: int(m["count"]), default=None)
        return {
            **base,
            "kind": "annual",
            "summaryText": lead(
                f"聊得最多的是 {top['month'][:4]} 年 {int(top['month'][5:7])} 月，"
                f"有 {int(top['count']):,} 条消息。"
                if top
                else "每个月的消息数。"
            ),
            "series": part(
                "monthly",
                [{"label": str(m["month"]), "value": int(m["count"])} for m in monthly],
            ),
        }

    if mod.id == "epilogue":
        return {
            **base,
            "kind": "epilogue",
            "summaryText": epilogue_text or "谢谢每一位说过话的群友，我们接着聊。",
        }

    return None
