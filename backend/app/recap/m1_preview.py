"""M1 lightweight preview SceneBundle builder (kept cleanly decoupled from M3 studio redactor)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.domain.contracts import ShareSafeBundle
from app.domain.entities import MemberProfile
from app.domain.enums import AvailabilityStatus, DisplayMode, EvidenceTier
from app.domain.ids import MemberKey
from app.domain.metrics import MetricResult
from app.governance.identity import IdentityPresenter


def build_m1_preview_bundle(
    *,
    group_name: str,
    members: Sequence[MemberProfile],
    metrics: Mapping[str, MetricResult[Any]],
    theme_id: str = "yearbook",
    frozen: bool = False,
) -> ShareSafeBundle:
    """Build a privacy-safe M1 preview SceneBundle from evaluated L1 metrics."""
    presenter = IdentityPresenter(members)

    def safe_name(mk: str) -> str:
        return str(presenter.resolve(MemberKey(mk), DisplayMode.SHARE))

    overview_res = metrics.get("group.overview")
    rhythm_res = metrics.get("time.rhythm")
    daily_res = metrics.get("time.daily")
    social_res = metrics.get("social.interactions")
    emote_res = metrics.get("emote.overview")
    person_res = metrics.get("person.profiles")

    ov = (overview_res.data if overview_res and overview_res.data else {}) or {}
    funnel = ov.get("funnel") or {}
    first_date = ov.get("first_date")
    last_date = ov.get("last_date")
    period_label = (
        f"{first_date} 至 {last_date}（{ov.get('span_calendar_days', 0)} 自然日 / "
        f"{ov.get('active_days', 0)} 活跃日）"
        if first_date and last_date
        else "暂无有效发言记录"
    )

    cards: list[dict[str, Any]] = [
        {
            "id": "group-overview",
            "title": "群聊概览",
            "availability": (
                overview_res.availability.value
                if overview_res
                else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (
                f"共记录有效发言 {funnel.get('valid_message_count', 0):,} 条，"
                f"观察到 {ov.get('speaker_count', 0)} 位发言成员，"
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
            ],
            "disclaimer": ov.get("active_rate_note"),
        }
    ]

    rh = (rhythm_res.data if rhythm_res and rhythm_res.data else {}) or {}
    dl = (daily_res.data if daily_res and daily_res.data else {}) or {}
    busiest_day = dl.get("busiest_day") or {}
    busiest_min = dl.get("busiest_minute") or {}
    hourly_vals = rh.get("hourly") or []
    night_pct = round(float((rh.get("periods") or {}).get("night", {}).get("share", 0)) * 100, 1)
    weekend_pct = round(float((rh.get("weekend") or {}).get("weekend_share", 0)) * 100, 1)
    cards.append(
        {
            "id": "time-rhythm",
            "title": "时间节奏",
            "availability": (
                rhythm_res.availability.value
                if rhythm_res
                else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (
                f"全天最活跃时段为 {rh.get('peak_hour', 0):02d}:00，"
                f"最忙自然日为 {busiest_day.get('date', '-')}"
                f"（{busiest_day.get('count', 0)} 条），"
                f"最忙自然分钟达 {busiest_min.get('count', 0)} 条。"
            ),
            "series": [{"label": f"{h:02d}时", "value": int(v)} for h, v in enumerate(hourly_vals)],
            "kpis": [
                {
                    "label": "最忙自然日",
                    "value": f"{busiest_day.get('date', '-')} ({busiest_day.get('count', 0)})",
                },
                {"label": "最忙自然分钟", "value": f"{busiest_min.get('count', 0)} 条"},
                {"label": "深夜发言占比", "value": f"{night_pct}%"},
                {"label": "周末发言占比", "value": f"{weekend_pct}%"},
            ],
        }
    )

    hidden_keys = {str(m.member_key) for m in members if m.hide_in_share}
    pr = (person_res.data if person_res and person_res.data else {}) or {}
    top_members = [
        {
            "rank": int(p["rank"]),
            "label": safe_name(str(p["member_key"])),
            "value": int(p["valid_message_count"]),
            "extra": (
                f"{p['active_days']} 活跃日"
                + (
                    f" · 头衔：{p['latest_title']}"
                    if (p.get("latest_title") and str(p["member_key"]) not in hidden_keys)
                    else ""
                )
            ),
        }
        for p in (pr.get("profiles") or [])[:10]
    ]
    cards.append(
        {
            "id": "member-ranking",
            "title": "核心发言成员排行",
            "availability": (
                person_res.availability.value
                if person_res
                else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (
                f"展示有效发言 Top {len(top_members)}（隐藏成员已自动切换为匿名代号）。"
            ),
            "rankings": top_members,
            "disclaimer": (pr.get("title_snapshot") or {}).get("disclaimer"),
        }
    )

    sc = (social_res.data if social_res and social_res.data else {}) or {}
    part = sc.get("partition") or {}
    top_pairs = [
        {
            "rank": int(p["rank"]),
            "label": f"{safe_name(str(p['member_a']))} ↔ {safe_name(str(p['member_b']))}",
            "value": int(p["total"]),
            "extra": f"{p['a_to_b']} / {p['b_to_a']}",
        }
        for p in (sc.get("top_mutual_pairs") or [])[:8]
    ]
    cards.append(
        {
            "id": "social-summary",
            "title": "明确互动摘要",
            "availability": (
                social_res.availability.value
                if social_res
                else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (
                f"去重明确互动总计 {part.get('all', 0):,} 次"
                f"（纯成员 {part.get('human_only', 0):,}，"
                f"人机 {part.get('bot_human', 0):,}，"
                f"机器间 {part.get('bot_bot', 0):,}）。"
            ),
            "kpis": [
                {"label": "全部互动", "value": f"{part.get('all', 0):,}"},
                {"label": "纯成员互动", "value": f"{part.get('human_only', 0):,}"},
                {"label": "人机互动", "value": f"{part.get('bot_human', 0):,}"},
                {"label": "有向互动对", "value": f"{sc.get('directed_pair_count', 0)}"},
            ],
            "rankings": top_pairs,
        }
    )

    em = (emote_res.data if emote_res and emote_res.data else {}) or {}
    top_emojis = [
        {
            "rank": int(item["rank"]),
            "label": str(item["cluster"]),
            "value": int(item["count"]),
            "extra": "Unicode Emoji",
        }
        for item in (em.get("emoji") or {}).get("top_emojis", [])[:8]
    ]
    cards.append(
        {
            "id": "emote-summary",
            "title": "基础表情与贴纸统计",
            "availability": (
                emote_res.availability.value if emote_res else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (
                f"四类表情共使用 {em.get('total_emote_count', 0):,} 次："
                f"贴纸 {em.get('sticker_count', 0):,}、"
                f"QQ 内置 {em.get('qq_face_count', 0):,}、"
                f"商城 {em.get('market_face_count', 0):,}、"
                f"Emoji {em.get('unicode_emoji_count', 0):,}。"
            ),
            "kpis": [
                {"label": "自定义贴纸", "value": f"{em.get('sticker_count', 0):,}"},
                {"label": "QQ 内置表情", "value": f"{em.get('qq_face_count', 0):,}"},
                {"label": "商城表情", "value": f"{em.get('market_face_count', 0):,}"},
                {"label": "Unicode Emoji", "value": f"{em.get('unicode_emoji_count', 0):,}"},
            ],
            "rankings": top_emojis,
        }
    )

    hidden_count = sum(1 for m in members if m.hide_in_share)
    warnings = (
        [f"已按最新隐私策略对 {hidden_count} 位成员启用匿名代号遮蔽"] if hidden_count > 0 else []
    )

    return ShareSafeBundle(
        schema_version="1.0.0",
        theme_id=theme_id,
        group_title=group_name,
        period_label=period_label,
        frozen=frozen,
        cards=cards,
        privacy_warnings=warnings,
    )
