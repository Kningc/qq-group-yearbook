"""Personal perspective scene builder for ShareRedactor (strictly privacy-redacted)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from typing import Any

from app.domain.enums import AvailabilityStatus, EvidenceTier
from app.recap.privacy_guard import (
    LivePrivacyContext,
    contains_sensitive_share_term,
    resolve_safe_share_name,
    resolve_safe_share_title,
)


def build_personal_bundles(
    *,
    snapshot_payload: Mapping[str, Any],
    privacy_ctx: LivePrivacyContext,
    period_label: str,
    period_badge: str,
    group_title: str,
    enable_personal_views: bool,
    embedded_assets: Mapping[str, str],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Build personal perspective scene bundles for all non-hidden, non-bot speakers.

    Returns `(personal_bundles, member_key_to_person_id_map)`.
    Hidden members are strictly excluded from BOTH personal bundles AND partner lists.
    Zero `member_key`, `uid`, `uin`, or `remark` ever enters any returned personal bundle.
    """
    if not enable_personal_views or privacy_ctx.anonymous_mode:
        return [], {}

    metrics = snapshot_payload.get("metrics") or {}
    person_data = (metrics.get("person.profiles") or {}).get("data") or {}
    profiles = list(person_data.get("profiles") or [])
    title_disclaimer = (person_data.get("title_snapshot") or {}).get("disclaimer")

    traj_data = (metrics.get("life.trajectory") or {}).get("data") or {}
    week_labels = list(traj_data.get("week_labels") or [])
    traj_by_mk = {str(lane["member_key"]): lane for lane in (traj_data.get("lanes") or [])}

    habit_data = (metrics.get("word.habit") or {}).get("data") or {}
    habit_by_mk = {str(m["member_key"]): m for m in (habit_data.get("members") or [])}

    beh_res = metrics.get("play.behavior_card") or {}
    beh_data = beh_res.get("data") or {}
    beh_disclaimer = beh_data.get("disclaimer")
    beh_by_mk = {str(c["member_key"]): c for c in (beh_data.get("cards") or [])}

    social_data = (metrics.get("social.interactions") or {}).get("data") or {}
    personal_raw = snapshot_payload.get("personal_raw") or {}

    # Build per-member mutual partners map from social.interactions, strictly excluding hidden!
    partners_by_mk: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for pair in social_data.get("top_mutual_pairs") or []:
        ma = str(pair.get("member_a", ""))
        mb = str(pair.get("member_b", ""))
        if not ma or not mb:
            continue
        if ma in privacy_ctx.hidden_keys or mb in privacy_ctx.hidden_keys:
            continue
        tot = int(pair.get("total", 0))
        a2b = int(pair.get("a_to_b", 0))
        b2a = int(pair.get("b_to_a", 0))
        partners_by_mk[ma].append(
            {
                "partner_key": mb,
                "total": tot,
                "sent": a2b,
                "recv": b2a,
            }
        )
        partners_by_mk[mb].append(
            {
                "partner_key": ma,
                "total": tot,
                "sent": b2a,
                "recv": a2b,
            }
        )

    # Also supplement from directed pairs if mutual pairs had few entries for a member
    for dp in social_data.get("top_directed_pairs") or []:
        fm = str(dp.get("from_member", ""))
        tm = str(dp.get("to_member", ""))
        if not fm or not tm:
            continue
        if fm in privacy_ctx.hidden_keys or tm in privacy_ctx.hidden_keys:
            continue
        if not any(x["partner_key"] == tm for x in partners_by_mk[fm]):
            partners_by_mk[fm].append(
                {
                    "partner_key": tm,
                    "total": int(dp.get("count", 0)),
                    "sent": int(dp.get("count", 0)),
                    "recv": 0,
                }
            )

    member_by_key = {str(m.member_key): m for m in privacy_ctx.effective_members}
    bundles: list[dict[str, Any]] = []
    mk_to_pid: dict[str, str] = {}
    used_pids: set[str] = set()

    for prof in profiles:
        mk = str(prof.get("member_key", ""))
        if not mk or mk in privacy_ctx.hidden_keys:
            continue
        meta = member_by_key.get(mk)
        if meta is not None and meta.is_bot_confirmed:
            continue

        seq = meta.member_seq if meta is not None else len(bundles) + 1
        person_id = f"p{seq:02d}"
        while person_id in used_pids:
            seq += 1
            person_id = f"p{seq:02d}"
        used_pids.add(person_id)
        mk_to_pid[mk] = person_id
        display_name = resolve_safe_share_name(privacy_ctx, mk)
        raw_title = meta.latest_title if meta is not None else prof.get("latest_title")
        latest_title = resolve_safe_share_title(
            privacy_ctx, str(raw_title) if raw_title is not None else None
        )

        raw = personal_raw.get(mk) or {}
        hourly = list(raw.get("hourly") or [0] * 24)
        peak_hr = int(prof.get("peak_hour", 0))
        night_pct = round(float(prof.get("night_share", 0.0)) * 100.0, 1)

        lane = traj_by_mk.get(mk)
        habit = habit_by_mk.get(mk)
        beh = beh_by_mk.get(mk)

        # Partners list (safe display names only)
        raw_partners = sorted(
            partners_by_mk.get(mk, []),
            key=lambda x: (-int(x["total"]), str(x["partner_key"])),
        )[:6]
        partner_rankings = [
            {
                "rank": idx,
                "label": resolve_safe_share_name(privacy_ctx, str(p["partner_key"])),
                "value": int(p["total"]),
                "extra": f"发起 {p['sent']} · 收到 {p['recv']}",
            }
            for idx, p in enumerate(raw_partners, start=1)
        ]

        # Personal stickers & emojis
        stickers = [
            {
                "md5": str(st["md5"]),
                "count": int(st["count"]),
                "dataUri": embedded_assets.get(str(st["md5"]).lower()),
            }
            for st in (raw.get("top_stickers") or [])[:6]
        ]
        top_emojis = [
            {"rank": idx, "label": str(em["cluster"]), "value": int(em["count"])}
            for idx, em in enumerate((raw.get("top_emojis") or [])[:6], start=1)
        ]

        # Personal vocab fingerprint (exclude any account tokens or hidden member names)
        vocab_terms = [
            {
                "rank": idx,
                "label": str(t["term"]),
                "value": int(t.get("member_tf", 0)),
                "extra": f"Log-Odds z={float(t.get('z_score', 0.0)):.2f}",
            }
            for idx, t in enumerate(
                [
                    row
                    for row in ((habit or {}).get("terms") or [])
                    if not contains_sensitive_share_term(str(row.get("term", "")), privacy_ctx)
                ][:10],
                start=1,
            )
        ]

        # Behavior 4-letter card (strictly de-psychometric)
        behavior_card: dict[str, Any] | None = None
        if beh is not None:
            axes_raw = beh.get("axes") or {}
            axis_meta = [
                ("EI", "活跃密度", "E 高频输出", "I 沉稳克制"),
                ("NS", "话题广度", "N 广泛发散", "S 聚焦深耕"),
                ("FT", "互动倾向", "F 积极呼应", "T 独立表达"),
                ("JP", "作息规律", "J 节奏规律", "P 随性出没"),
            ]
            axes_list = []
            for key, title_zh, left_desc, right_desc in axis_meta:
                ax = axes_raw.get(key) or {}
                axes_list.append(
                    {
                        "axis": key,
                        "title": title_zh,
                        "letter": str(ax.get("letter", "")),
                        "value": float(ax.get("value", 0.0)),
                        "median": float(ax.get("median", 0.0)),
                        "isBoundaryTie": bool(ax.get("is_boundary_tie", False)),
                        "leftLabel": left_desc,
                        "rightLabel": right_desc,
                        "formula": str(ax.get("formula", "")),
                    }
                )
            behavior_card = {
                "availability": AvailabilityStatus.OK.value,
                "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
                "code": str(beh.get("code", "")),
                "hasBoundaryTie": bool(beh.get("has_boundary_tie", False)),
                "axes": axes_list,
                "disclaimer": beh_disclaimer
                or "仅基于群内相对分位的互动偏好趣味标签，绝非心理人格测评。",
            }

        cards: list[dict[str, Any]] = [
            {
                "id": "personal-overview",
                "kind": "personal_overview",
                "title": "个人发言总览与参与轨迹",
                "subtitle": f"在 {group_title} 的阶段活跃档案",
                "availability": AvailabilityStatus.OK.value,
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": (
                    f"共发出有效消息 {int(prof.get('valid_message_count', 0)):,} 条"
                    f"（群内第 #{int(prof.get('rank', 0))}），"
                    f"活跃 {int(prof.get('active_days', 0))} 天，"
                    f"最长连续出勤 {int(prof.get('longest_streak_days', 0))} 天。"
                ),
                "kpis": [
                    {"label": "有效发言", "value": f"{int(prof.get('valid_message_count', 0)):,}"},
                    {"label": "活跃天数", "value": f"{int(prof.get('active_days', 0))} 天"},
                    {
                        "label": "最长连签",
                        "value": f"{int(prof.get('longest_streak_days', 0))} 天",
                    },
                    {
                        "label": "篇均字数",
                        "value": f"{float(prof.get('avg_chars_per_analyzable', 0.0)):.1f} 字",
                    },
                    {
                        "label": "发起 / 收到互动",
                        "value": (
                            f"{int(prof.get('interactions_sent', 0))} / "
                            f"{int(prof.get('interactions_recv', 0))}"
                        ),
                    },
                ],
                "trajectory": (
                    {
                        "statusZh": str(lane.get("status_zh", "")),
                        "firstDate": str(lane.get("first_date", "")),
                        "lastDate": str(lane.get("last_date", "")),
                        "maxGapDays": int(lane.get("max_gap_days", 0)),
                        "weeks": [
                            {"label": lbl, "value": int(val)}
                            for lbl, val in zip(
                                week_labels, lane.get("weekly_counts") or [], strict=False
                            )
                        ],
                    }
                    if lane is not None
                    else None
                ),
                "disclaimer": title_disclaimer if latest_title else None,
            },
            {
                "id": "personal-rhythm",
                "kind": "time_rhythm",
                "title": "个人作息节奏",
                "subtitle": "24 小时活跃分布",
                "availability": AvailabilityStatus.OK.value,
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": (
                    f"最常出没时段为 {peak_hr:02d}:00，深夜（00–05 时）发言占比 {night_pct}%。"
                ),
                "kpis": [
                    {"label": "最活跃小时", "value": f"{peak_hr:02d}:00"},
                    {"label": "深夜发言占比", "value": f"{night_pct}%"},
                ],
                "series": [{"label": f"{h:02d}时", "value": int(v)} for h, v in enumerate(hourly)],
            },
            {
                "id": "personal-vocab",
                "kind": "ranking",
                "title": "个人词汇指纹",
                "subtitle": "基于平滑对数优势比（Log-Odds）识别的专属高频词",
                "availability": (
                    AvailabilityStatus.OK.value
                    if vocab_terms
                    else AvailabilityStatus.INSUFFICIENT_SAMPLE.value
                ),
                "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
                "summaryText": (
                    f"相较全群语料，最具个人辨识度的 Top {len(vocab_terms)} 表达。"
                    if vocab_terms
                    else "个人有效文本不足 30 条或全群发言人不足 3 人，暂不生成词汇指纹。"
                ),
                "rankings": vocab_terms,
            },
            {
                "id": "personal-emotes",
                "kind": "sticker_wall",
                "title": "最常用表情与贴纸",
                "subtitle": "自定义表情包与 Unicode Emoji 偏好",
                "availability": (
                    AvailabilityStatus.OK.value
                    if (stickers or top_emojis)
                    else AvailabilityStatus.VALID_ZERO.value
                ),
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": (
                    f"共发出贴纸 {int(prof.get('sticker_count', 0))} 次、"
                    f"QQ/商城表情 {int(prof.get('face_count', 0))} 次、"
                    f"Emoji {int(prof.get('emoji_count', 0))} 次。"
                ),
                "stickers": stickers,
                "rankings": top_emojis,
            },
            {
                "id": "personal-partners",
                "kind": "ranking",
                "title": "最亲密互动搭档",
                "subtitle": "基于明确 @ 与引用回复统计（已自动隐去隐藏成员）",
                "availability": (
                    AvailabilityStatus.OK.value
                    if partner_rankings
                    else AvailabilityStatus.VALID_ZERO.value
                ),
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": (
                    f"与你互动最频繁的 {len(partner_rankings)} 位群友。"
                    if partner_rankings
                    else "当前区间内暂无可展示的公开互动搭档记录。"
                ),
                "rankings": partner_rankings,
            },
        ]

        if behavior_card is not None:
            cards.append(
                {
                    "id": "personal-behavior-card",
                    "kind": "behavior_card",
                    "title": "群聊行为四字母卡",
                    "subtitle": "去测评化的群内互动偏好趣味名片",
                    "availability": AvailabilityStatus.OK.value,
                    "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
                    "summaryText": f"当前阶段的群聊互动偏好组合为「{behavior_card['code']}」。",
                    "behaviorCard": behavior_card,
                    "disclaimer": behavior_card["disclaimer"],
                }
            )

        bundles.append(
            {
                "personId": person_id,
                "displayName": display_name,
                "titleSnapshot": latest_title,
                "titleDisclaimer": title_disclaimer if latest_title else None,
                "rank": int(prof.get("rank", 0)),
                "validMessageCount": int(prof.get("valid_message_count", 0)),
                "activeDays": int(prof.get("active_days", 0)),
                "longestStreakDays": int(prof.get("longest_streak_days", 0)),
                "peakHour": peak_hr,
                "nightSharePct": night_pct,
                "behaviorCode": behavior_card["code"] if behavior_card else None,
                "behaviorCard": behavior_card,
                "topWords": [t["label"] for t in vocab_terms[:5]],
                "topPartner": partner_rankings[0]["label"] if partner_rankings else None,
                "topStickers": stickers[:4],
                "periodLabel": period_label,
                "periodBadge": period_badge,
                "epilogue": f"感谢 {display_name} 在 {group_title} 留下的每一条回响。",
                "cards": cards,
            }
        )

    return bundles, mk_to_pid
