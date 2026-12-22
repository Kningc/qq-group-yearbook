"""Lightweight preview SceneBundle builder, separate from the studio redactor."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.domain.contracts import ShareSafeBundle
from app.domain.entities import MemberProfile
from app.domain.enums import AvailabilityStatus, DisplayMode, EvidenceTier
from app.domain.ids import MemberKey
from app.domain.metrics import MetricResult
from app.governance.identity import IdentityPresenter
from app.recap.wording import EMOTE_KINDS, day_text, hour_text, number_text, period_text


def build_quick_preview_bundle(
    *,
    group_name: str,
    members: Sequence[MemberProfile],
    metrics: Mapping[str, MetricResult[Any]],
    theme_id: str = "yearbook",
    frozen: bool = False,
) -> ShareSafeBundle:
    """Build a privacy-safe quick preview SceneBundle from evaluated L1 metrics."""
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
    period_label = period_text(
        first_date, last_date, int(ov.get("span_calendar_days", 0)), int(ov.get("active_days", 0))
    )

    cards: list[dict[str, Any]] = [
        {
            "id": "group-overview",
            "title": "我们聊了多少",
            "availability": (
                overview_res.availability.value
                if overview_res
                else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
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
            "disclaimer": "只数得到说过话的人，一直潜水的群友不在内。",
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
            "title": "什么时候最热闹",
            "availability": (
                rhythm_res.availability.value
                if rhythm_res
                else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (
                f"{hour_text(int(rh.get('peak_hour', 0)))}多最热闹。"
                + (
                    f"消息最多的一天是 {day_text(busiest_day['date'], with_year=True)}，"
                    f"一共 {busiest_day.get('count', 0):,} 条。"
                    if busiest_day.get("date")
                    else ""
                )
            ),
            "series": [{"label": f"{h:02d}时", "value": int(v)} for h, v in enumerate(hourly_vals)],
            "kpis": [
                {"label": "一分钟里最多", "value": f"{busiest_min.get('count', 0)} 条"},
                {"label": "凌晨发的消息（0–6 点）", "value": f"{night_pct}%"},
                {"label": "周末发的消息", "value": f"{weekend_pct}%"},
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
                f"{p['active_days']} 天说过话"
                + (
                    f" · {p['latest_title']}"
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
            "title": "谁说得最多",
            "availability": (
                person_res.availability.value
                if person_res
                else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (f"消息最多的 {len(top_members)} 位群友，隐藏的成员用编号代替。"),
            "rankings": top_members,
            "disclaimer": "群头衔以导出聊天记录那天为准。",
        }
    )

    sc = (social_res.data if social_res and social_res.data else {}) or {}
    part = sc.get("partition") or {}
    top_pairs = [
        {
            "rank": int(p["rank"]),
            "label": f"{safe_name(str(p['member_a']))} × {safe_name(str(p['member_b']))}",
            "value": int(p["total"]),
            "extra": f"前者主动 {p['a_to_b']} 次，后者主动 {p['b_to_a']} 次",
        }
        for p in (sc.get("top_mutual_pairs") or [])[:8]
    ]
    cards.append(
        {
            "id": "social-summary",
            "title": "谁和谁聊得最多",
            "availability": (
                social_res.availability.value
                if social_res
                else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (f"群友之间互相 @ 和引用回复了 {part.get('human_only', 0):,} 次。"),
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
    )

    em = (emote_res.data if emote_res and emote_res.data else {}) or {}
    top_emojis = [
        {
            "rank": int(item["rank"]),
            "label": str(item["cluster"]),
            "value": int(item["count"]),
        }
        for item in (em.get("emoji") or {}).get("top_emojis", [])[:8]
    ]
    cards.append(
        {
            "id": "emote-summary",
            "title": "最爱用的表情",
            "availability": (
                emote_res.availability.value if emote_res else AvailabilityStatus.NOT_COMPUTED.value
            ),
            "evidenceTier": EvidenceTier.RECORDED_FACT.value,
            "summaryText": (f"一共发了 {em.get('total_emote_count', 0):,} 个表情。"),
            "kpis": [
                {"label": label, "value": f"{em[key]:,}"}
                for label, key in EMOTE_KINDS
                if em.get(key)
            ],
            "rankings": top_emojis,
        }
    )

    hidden_count = sum(1 for m in members if m.hide_in_share)
    warnings = [f"已隐藏 {hidden_count} 位成员，用编号代替他们的名字"] if hidden_count > 0 else []

    return ShareSafeBundle(
        schema_version="1.0.0",
        theme_id=theme_id,
        group_title=group_name,
        period_label=period_label,
        frozen=frozen,
        cards=cards,
        privacy_warnings=warnings,
    )
