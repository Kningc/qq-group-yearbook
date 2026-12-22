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
                    f"{p['active_days']} 活跃日"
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
                f"共沉淀有效发言 {funnel.get('valid_message_count', 0):,} 条，"
                f"覆盖 {ov.get('active_days', 0)}/{ov.get('span_calendar_days', 0)} 日，"
                f"自然日日均 {ov.get('avg_per_calendar_day', 0)} 条、"
                f"活跃日日均 {ov.get('avg_per_active_day', 0)} 条。"
            ),
            "kpis": [
                {"label": "有效发言", "value": f"{funnel.get('valid_message_count', 0):,}"},
                {
                    "label": "可分析文本",
                    "value": f"{funnel.get('analyzable_text_message_count', 0):,}",
                },
                {"label": "观察发言人数", "value": f"{ov.get('speaker_count', 0)}"},
                {
                    "label": "活跃日 / 自然日",
                    "value": f"{ov.get('active_days', 0)} / {ov.get('span_calendar_days', 0)}",
                },
                {"label": "自然日日均", "value": f"{ov.get('avg_per_calendar_day', 0)}"},
                {"label": "活跃日日均", "value": f"{ov.get('avg_per_active_day', 0)}"},
            ],
            "rankings": top_speakers,
            "disclaimer": ov.get("active_rate_note"),
        }

    if mod.id == "time-rhythm":
        rh = (metrics.get("time.rhythm") or {}).get("data") or {}
        dl = (metrics.get("time.daily") or {}).get("data") or {}
        seg = (metrics.get("time.segmentation") or {}).get("data") or {}
        b_day = dl.get("busiest_day") or {}
        b_min = dl.get("busiest_minute") or {}
        night_pct = round(
            float((rh.get("periods") or {}).get("night", {}).get("share", 0)) * 100, 1
        )
        weekend_pct = round(float((rh.get("weekend") or {}).get("weekend_share", 0)) * 100, 1)
        calendar = dl.get("calendar") or []
        return {
            **base,
            "kind": "time_rhythm",
            "summaryText": (
                f"群聊最热时段集中在 {rh.get('peak_hour', 0):02d}:00，"
                f"最忙自然日为 {b_day.get('date', '-')}（{b_day.get('count', 0)} 条），"
                f"最忙一分钟飙升至 {b_min.get('count', 0)} 条。"
            ),
            "kpis": [
                {"label": "高峰时段", "value": f"{rh.get('peak_hour', 0):02d}:00"},
                {
                    "label": "最忙自然日",
                    "value": f"{b_day.get('date', '-')} ({b_day.get('count', 0)})",
                },
                {"label": "最忙一分钟", "value": f"{b_min.get('count', 0)} 条"},
                {"label": "深夜 / 周末占比", "value": f"{night_pct}% / {weekend_pct}%"},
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
                    "labelZh": str(s.get("label_zh", "")),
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
        dens = wd.get("density") or {}
        cloud = [
            {
                "rank": idx,
                "label": str(item["term"]),
                "value": int(item["doc_freq"]),
                "extra": (
                    f"千条提及 {item.get('mention_rate', 0)} · {item.get('unique_users', 0)} 人"
                ),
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
                f"共解析 {dens.get('analyzable_text_count', 0):,} 条正文，"
                f"分词 {dens.get('total_tokens', 0):,} 次，"
                f"词表 {dens.get('unique_tokens', 0):,} 词。"
            ),
            "kpis": [
                {"label": "可分析文本", "value": f"{dens.get('analyzable_text_count', 0):,}"},
                {"label": "独立词项", "value": f"{dens.get('unique_tokens', 0):,}"},
                {"label": "篇均词数", "value": f"{dens.get('avg_tokens_per_text', 0)}"},
            ],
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
                    "extra": f"{item.get('unique_users', 0)} 人 · {item.get('rounds', 0)} 轮",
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
                safe_label = f"多人复读接龙 #{idx}（已隐去长句原文）"
            else:
                safe_label = sanitize_share_text(raw_txt, privacy_ctx)
            chains.append({"text": safe_label, "length": length, "uniqueUsers": uniq_users})

        return {
            **base,
            "kind": "memes",
            "summaryText": (
                f"共捕获多人复读接龙 {rep.get('chain_count', 0)} 轮（已剔除单人刷屏），"
                f"最长接龙达 {rep.get('longest_chain', 0)} 条，入榜热门短梗 {len(hot_memes)} 个。"
            ),
            "kpis": [
                {"label": "多人接龙轮数", "value": f"{rep.get('chain_count', 0)}"},
                {"label": "最长接龙", "value": f"{rep.get('longest_chain', 0)} 条"},
                {"label": "热门短梗", "value": f"{len(hot_memes)} 个"},
                {"label": "数字梗", "value": f"{len(mm.get('numeric') or [])} 个"},
            ],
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
                "extra": "Unicode Emoji",
            }
            for item in ((em.get("emoji") or {}).get("top_emojis") or [])[:8]
        ]
        # Strictly zero local-disk Class-B diagnostics inside shareable bundles!
        fact_note = "排行榜名次 100% 依据聊天记录统计生成；未内嵌或缺失实图的贴纸自动展示缺图占位。"
        return {
            **base,
            "kind": "sticker_wall",
            "summaryText": (
                f"四类表情共使用 {em.get('total_emote_count', 0):,} 次，"
                f"贴纸 {em.get('sticker_count', 0):,} 次"
                f"（{pack.get('unique_md5_count', 0)} 种）。"
            ),
            "kpis": [
                {"label": "自定义贴纸", "value": f"{em.get('sticker_count', 0):,}"},
                {"label": "QQ 内置表情", "value": f"{em.get('qq_face_count', 0):,}"},
                {"label": "商城表情", "value": f"{em.get('market_face_count', 0):,}"},
                {"label": "Unicode Emoji", "value": f"{em.get('unicode_emoji_count', 0):,}"},
            ],
            "stickers": stickers,
            "rankings": top_emojis,
            "disclaimer": fact_note,
        }

    if mod.id == "social-network":
        sc = (metrics.get("social.interactions") or {}).get("data") or {}
        net = (metrics.get("social.network") or {}).get("data") or {}
        part = sc.get("partition") or {}
        net_sum = net.get("summary") or {}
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
                "extra": f"{p['a_to_b']} / {p['b_to_a']}",
            }
            for idx, p in enumerate(visible_pairs[:10], start=1)
        ]
        return {
            **base,
            "kind": "social",
            "summaryText": (
                f"明确互动总计 {part.get('all', 0):,} 次（纯成员 {part.get('human_only', 0):,}、"
                f"人机 {part.get('bot_human', 0):,}、机器间 {part.get('bot_bot', 0):,}），"
                f"识别 {net_sum.get('community_count', 0)} 个互动社群。"
            ),
            "kpis": [
                {"label": "全部明确互动", "value": f"{part.get('all', 0):,}"},
                {"label": "纯成员互动", "value": f"{part.get('human_only', 0):,}"},
                {"label": "人机互动", "value": f"{part.get('bot_human', 0):,}"},
                {
                    "label": "社群 / 闭合三角",
                    "value": f"{net_sum.get('community_count', 0)} / {net_sum.get('closed_triangles', 0)}",  # noqa: E501
                },
            ],
            "rankings": top_pairs,
        }

    if mod.id == "events-highlights":
        ev_list = (composite.get("events") or {}).get("items") or []
        hl_list = (composite.get("highlights") or {}).get("items") or []
        items: list[dict[str, Any]] = [
            {
                "badge": "人工钉选",
                "title": p["title"],
                "summary": p["summary"],
                "quotes": p["quotes"],
            }
            for p in selected_pins
        ]
        for ev in ev_list[:5]:
            items.append(
                {
                    "badge": "高密度事件",
                    "title": sanitize_share_text(str(ev.get("title", "高热讨论窗口")), privacy_ctx),
                    "summary": (
                        f"{ev.get('time_label', '')} · {ev.get('message_count', 0)} 条 · "
                        f"{ev.get('unique_speakers', 0)} 人 · {ev.get('thread_count', 1)} 并行话题"
                    ),
                    "quotes": [],
                }
            )
        if not items:
            for hl in hl_list[:5]:
                items.append(
                    {
                        "badge": "名场面候选",
                        "title": sanitize_share_text(str(hl.get("title", "名场面")), privacy_ctx),
                        "summary": sanitize_share_text(str(hl.get("summary", "")), privacy_ctx),
                        "quotes": [],
                    }
                )
        return {
            **base,
            "kind": "highlights",
            "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
            "summaryText": (
                f"共收录 {len(selected_pins)} 个钉选名场面与 {len(ev_list[:5])} 个高峰事件。"
            ),
            "highlights": items[:8],
        }

    if mod.id == "group-records":
        rec = (metrics.get("rec.records") or {}).get("data") or {}
        life = (metrics.get("life.activity") or {}).get("data") or {}
        longest = rec.get("longest_message") or {}
        longest_mk = str(longest.get("member_key", ""))
        longest_author = (
            _safe_name(privacy_ctx, longest_mk)
            if _visible_member(privacy_ctx, longest_mk)
            else "匿名群友"
        )
        b_day = rec.get("busiest_day") or {}
        b_min = rec.get("busiest_minute") or {}
        burst = rec.get("image_burst") or {}
        revivals = [
            {
                "rank": idx,
                "label": _safe_name(privacy_ctx, str(r["member_key"])),
                "value": int(r["count"]),
                "extra": "沉寂后率先破冰",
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
                f"单条最长发言 {longest.get('char_count', 0)} 字（{longest_author}），"
                f"最长连续发图 {burst.get('max_consecutive_messages', 0)} 条，"
                f"最长静默 {life.get('longest_silence_hours', 0)} 小时。"
            ),
            "kpis": [
                {
                    "label": "最忙自然日",
                    "value": f"{b_day.get('date', '-')} ({b_day.get('count', 0)})",
                },
                {"label": "最忙自然分钟", "value": f"{b_min.get('count', 0)} 条"},
                {
                    "label": "最长单条消息",
                    "value": f"{longest.get('char_count', 0)} 字 ({longest_author})",
                },
                {
                    "label": "最长连续发图",
                    "value": f"{burst.get('max_consecutive_messages', 0)} 条",
                },
            ],
            "rankings": revivals,
        }

    if mod.id == "annual-comparison":
        rh = (metrics.get("time.rhythm") or {}).get("data") or {}
        monthly = rh.get("monthly") or []
        return {
            **base,
            "kind": "annual",
            "summaryText": f"全年共覆盖 {len(monthly)} 个自然月，展现各月发言波动轨迹。",
            "series": [{"label": str(m["month"]), "value": int(m["count"])} for m in monthly],
        }

    if mod.id == "epilogue":
        return {
            **base,
            "kind": "epilogue",
            "summaryText": epilogue_text or "感谢每一位群友在这一阶段留下的声音与默契。",
        }

    return None
