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
from app.recap.wording import STATUS_TEXT, hour_text, number_text


def build_personal_bundles(
    *,
    snapshot_payload: Mapping[str, Any],
    privacy_ctx: LivePrivacyContext,
    period_label: str,
    period_badge: str,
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
    title_disclaimer = "群头衔以导出聊天记录那天为准。"

    traj_data = (metrics.get("life.trajectory") or {}).get("data") or {}
    week_labels = list(traj_data.get("week_labels") or [])
    traj_by_mk = {str(lane["member_key"]): lane for lane in (traj_data.get("lanes") or [])}

    habit_data = (metrics.get("word.habit") or {}).get("data") or {}
    habit_by_mk = {str(m["member_key"]): m for m in (habit_data.get("members") or [])}

    beh_res = metrics.get("play.behavior_card") or {}
    beh_data = beh_res.get("data") or {}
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
                "extra": f"主动 {p['sent']} 次，收到 {p['recv']} 次",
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

        sent = [
            f" {int(prof[key]):,} {text}"
            for key, text in (
                ("sticker_count", "次表情包"),
                ("face_count", "次 QQ 和商城表情"),
                ("emoji_count", "个 emoji"),
            )
            if prof.get(key)
        ]

        # Personal vocab fingerprint (exclude any account tokens or hidden member names)
        vocab_terms = [
            {
                "rank": idx,
                "label": str(t["term"]),
                "value": int(t.get("member_tf", 0)),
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
                ("EI", "话多话少", "E 一开口就停不下", "I 点到为止"),
                ("NS", "用词", "N 花样多", "S 有固定说法"),
                ("FT", "和人互动", "F 常接话、常被接", "T 多半自己说"),
                ("JP", "出现时间", "J 比较固定", "P 随缘出现"),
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
                "disclaimer": "只是和群里其他人比聊天习惯，图个好玩，不是性格测试。",
            }

        cards: list[dict[str, Any]] = [
            {
                "id": "personal-overview",
                "kind": "personal_overview",
                "title": "说了多少",
                "subtitle": "消息数和每周的起伏",
                "availability": AvailabilityStatus.OK.value,
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": (
                    f"发了 {int(prof.get('valid_message_count', 0)):,} 条消息，"
                    f"在群里排第 {int(prof.get('rank', 0))}。"
                ),
                "kpis": [
                    {"label": "说过话的日子", "value": f"{int(prof.get('active_days', 0))} 天"},
                    {
                        "label": "最多连着来",
                        "value": f"{int(prof.get('longest_streak_days', 0))} 天",
                    },
                    {
                        "label": "平均每条",
                        "value": f"{number_text(prof.get('avg_chars_per_analyzable'))} 个字",
                    },
                    {
                        "label": "主动 @ 或回复别人",
                        "value": f"{int(prof.get('interactions_sent', 0)):,} 次",
                    },
                    {
                        "label": "被别人 @ 或回复",
                        "value": f"{int(prof.get('interactions_recv', 0)):,} 次",
                    },
                ],
                "trajectory": (
                    {
                        "statusZh": STATUS_TEXT.get(
                            str(lane.get("status_zh", "")), str(lane.get("status_zh", ""))
                        ),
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
                "title": "什么时候在群里",
                "subtitle": "一天 24 小时的消息分布",
                "availability": AvailabilityStatus.OK.value,
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": (
                    f"{hour_text(peak_hr)}多最常出现，"
                    f"凌晨 0 点到 6 点发的消息占 {number_text(night_pct)}%。"
                ),
                "series": [{"label": f"{h:02d}时", "value": int(v)} for h, v in enumerate(hourly)],
            },
            {
                "id": "personal-vocab",
                "kind": "ranking",
                "title": "常挂在嘴边的词",
                "subtitle": "和群里其他人比，说得特别多的词",
                "availability": (
                    AvailabilityStatus.OK.value
                    if vocab_terms
                    else AvailabilityStatus.INSUFFICIENT_SAMPLE.value
                ),
                "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
                "summaryText": (
                    f"最有个人特色的是「{vocab_terms[0]['label']}」。"
                    if vocab_terms
                    else "说的话还不够多，看不出特点。"
                ),
                "rankings": vocab_terms,
            },
            {
                "id": "personal-emotes",
                "kind": "sticker_wall",
                "title": "常用的表情",
                "subtitle": "发得最多的表情包和 emoji",
                "availability": (
                    AvailabilityStatus.OK.value
                    if (stickers or top_emojis)
                    else AvailabilityStatus.VALID_ZERO.value
                ),
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": (f"发了{'、'.join(sent)}。" if sent else "这段时间没有发过表情。"),
                "stickers": stickers,
                "rankings": top_emojis,
            },
            {
                "id": "personal-partners",
                "kind": "ranking",
                "title": "和谁聊得最多",
                "subtitle": "按互相 @ 和引用回复的次数算",
                "availability": (
                    AvailabilityStatus.OK.value
                    if partner_rankings
                    else AvailabilityStatus.VALID_ZERO.value
                ),
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": (
                    f"聊得最多的是{partner_rankings[0]['label']}。"
                    if partner_rankings
                    else "这段时间没有特别常聊的群友。"
                ),
                "rankings": partner_rankings,
            },
        ]

        if behavior_card is not None:
            cards.append(
                {
                    "id": "personal-behavior-card",
                    "kind": "behavior_card",
                    "title": "聊天习惯四字母",
                    "subtitle": "和群里其他人比出来的，图个好玩",
                    "availability": AvailabilityStatus.OK.value,
                    "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
                    "summaryText": f"这段时间的组合是 {behavior_card['code']}。",
                    "behaviorCard": behavior_card,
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
                "epilogue": f"谢谢{display_name}这段时间在群里说过的每一句话。",
                "cards": cards,
            }
        )

    return bundles, mk_to_pid
