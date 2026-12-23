"""Personal perspective scene builder for ShareRedactor (strictly privacy-redacted)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.domain.enums import AvailabilityStatus, EvidenceTier
from app.domain.recap_models import RecapPersonalConfig
from app.recap.ai_words import words_for
from app.recap.blocks import (
    PERSONAL_BLOCKS,
    PERSONAL_TITLES,
    Candidate,
    CardBlocks,
    is_blank,
    personal_blocks,
)
from app.recap.pools import (
    personal_emojis,
    personal_partners,
    personal_stickers,
    personal_words,
)
from app.recap.privacy_guard import (
    LivePrivacyContext,
    resolve_safe_share_name,
    resolve_safe_share_title,
)
from app.recap.wording import STATUS_TEXT, hour_text, number_text, quoted_terms


def _words_lead(blocks: CardBlocks, pool: list[Candidate]) -> str:
    """Name the most typical word only while the user keeps it on the page."""
    if not pool:
        return "说的话还不够多，看不出特点。"
    kept = blocks.preferred("words", pool)
    if not kept:
        return ""
    if kept[0] is pool[0]:
        return f"最有个人特色的是「{pool[0].label}」。"
    return f"常说{quoted_terms(c.label for c in kept[:3])}。"


def build_personal_bundles(
    *,
    snapshot_payload: Mapping[str, Any],
    privacy_ctx: LivePrivacyContext,
    period_label: str,
    period_badge: str,
    page_members: Sequence[str],
    config: RecapPersonalConfig,
    embedded_assets: Mapping[str, str],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Build personal perspective scene bundles for `page_members`.

    Returns `(personal_bundles, member_key_to_person_id_map)`.
    Hidden members are strictly excluded from BOTH personal bundles AND partner lists.
    Zero `member_key`, `uid`, `uin`, or `remark` ever enters any returned personal bundle.
    """
    if not page_members:
        return [], {}

    metrics = snapshot_payload.get("metrics") or {}
    person_data = (metrics.get("person.profiles") or {}).get("data") or {}
    profiles = list(person_data.get("profiles") or [])
    title_disclaimer = "群头衔以导出聊天记录那天为准。"

    traj_data = (metrics.get("life.trajectory") or {}).get("data") or {}
    week_labels = list(traj_data.get("week_labels") or [])
    traj_by_mk = {str(lane["member_key"]): lane for lane in (traj_data.get("lanes") or [])}

    beh_res = metrics.get("play.behavior_card") or {}
    beh_data = beh_res.get("data") or {}
    beh_by_mk = {str(c["member_key"]): c for c in (beh_data.get("cards") or [])}

    personal_raw = snapshot_payload.get("personal_raw") or {}
    partners_by_mk = personal_partners(snapshot_payload, privacy_ctx)

    member_by_key = {str(m.member_key): m for m in privacy_ctx.effective_members}
    bundles: list[dict[str, Any]] = []
    mk_to_pid: dict[str, str] = {}
    used_pids: set[str] = set()

    for prof in profiles:
        mk = str(prof.get("member_key", ""))
        if mk not in page_members:
            continue
        meta = member_by_key.get(mk)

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
        beh = beh_by_mk.get(mk)

        blocks = {card_id: personal_blocks(config, card_id, mk) for card_id in PERSONAL_BLOCKS}

        def lead(card_id: str, text: str, blocks: dict[str, CardBlocks] = blocks) -> str:
            return text if blocks[card_id].on("lead") else ""

        overview = blocks["personal-overview"]
        vocab = blocks["personal-vocab"]
        emotes = blocks["personal-emotes"]
        words = personal_words(snapshot_payload, privacy_ctx, mk)
        vocab_terms = vocab.rows("words", words)
        partners = partners_by_mk.get(mk, [])
        partner_rankings = blocks["personal-partners"].rows("partners", partners)
        sticker_pool = personal_stickers(snapshot_payload, mk, embedded_assets)
        emoji_pool = personal_emojis(snapshot_payload, mk)
        stickers = emotes.rows("stickers", sticker_pool)
        top_emojis = emotes.rows("emojis", emoji_pool)

        sent = [
            f"{int(prof[key]):,} {text}"
            for key, text in (
                ("sticker_count", "次表情包"),
                ("face_count", "次 QQ 和商城表情"),
                ("emoji_count", "个 emoji"),
            )
            if prof.get(key)
        ]

        # Behavior 4-letter card (strictly de-psychometric)
        behavior_card: dict[str, Any] | None = None
        if beh is not None and blocks["personal-behavior-card"].active:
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
                "title": PERSONAL_TITLES["personal-overview"],
                "subtitle": "消息数和每周的起伏",
                "availability": AvailabilityStatus.OK.value,
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": lead(
                    "personal-overview",
                    f"发了 {int(prof.get('valid_message_count', 0)):,} 条消息，"
                    f"在群里排第 {int(prof.get('rank', 0))}。",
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
                ]
                if overview.on("numbers")
                else [],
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
                    if lane is not None and overview.on("weeks")
                    else None
                ),
                "disclaimer": title_disclaimer if latest_title else None,
            },
            {
                "id": "personal-rhythm",
                "kind": "time_rhythm",
                "title": PERSONAL_TITLES["personal-rhythm"],
                "subtitle": "一天 24 小时的消息分布",
                "availability": AvailabilityStatus.OK.value,
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": lead(
                    "personal-rhythm",
                    f"{hour_text(peak_hr)}多最常出现，"
                    f"凌晨 0 点到 6 点发的消息占 {number_text(night_pct)}%。",
                ),
                "series": [{"label": f"{h:02d}时", "value": int(v)} for h, v in enumerate(hourly)]
                if blocks["personal-rhythm"].on("hourly")
                else [],
            },
            {
                "id": "personal-vocab",
                "kind": "ranking",
                "title": PERSONAL_TITLES["personal-vocab"],
                "subtitle": "和群里其他人比，说得特别多的词",
                "availability": (
                    AvailabilityStatus.OK.value
                    if words
                    else AvailabilityStatus.INSUFFICIENT_SAMPLE.value
                ),
                "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
                "summaryText": lead("personal-vocab", _words_lead(vocab, words)),
                "picked": vocab.picked_ids(),
                "rankings": vocab_terms,
            },
            {
                "id": "personal-emotes",
                "kind": "sticker_wall",
                "title": PERSONAL_TITLES["personal-emotes"],
                "subtitle": "表情包和 emoji",
                "availability": (
                    AvailabilityStatus.OK.value
                    if (sticker_pool or emoji_pool)
                    else AvailabilityStatus.VALID_ZERO.value
                ),
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": lead(
                    "personal-emotes",
                    f"发了 {'、'.join(sent)}。" if sent else "这段时间没有发过表情。",
                ),
                "picked": emotes.picked_ids(),
                "stickers": stickers,
                "rankings": top_emojis,
            },
            {
                "id": "personal-partners",
                "kind": "ranking",
                "title": PERSONAL_TITLES["personal-partners"],
                "subtitle": "按互相 @ 和引用回复的次数算",
                "availability": (
                    AvailabilityStatus.OK.value if partners else AvailabilityStatus.VALID_ZERO.value
                ),
                "evidenceTier": EvidenceTier.RECORDED_FACT.value,
                "summaryText": lead(
                    "personal-partners",
                    f"聊得最多的是{partners[0].label}。"
                    if partners
                    else "这段时间没有特别常聊的群友。",
                ),
                "rankings": partner_rankings,
            },
        ]

        if behavior_card is not None:
            cards.append(
                {
                    "id": "personal-behavior-card",
                    "kind": "behavior_card",
                    "title": PERSONAL_TITLES["personal-behavior-card"],
                    "subtitle": "和群里其他人比出来的，图个好玩",
                    "availability": AvailabilityStatus.OK.value,
                    "evidenceTier": EvidenceTier.ALGORITHMIC_INFERENCE.value,
                    "summaryText": lead(
                        "personal-behavior-card", f"这段时间的组合是 {behavior_card['code']}。"
                    ),
                    "behaviorCard": behavior_card
                    if blocks["personal-behavior-card"].on("letters")
                    else None,
                }
            )

        bundles.append(
            {
                "personId": person_id,
                "displayName": display_name,
                "intro": (
                    words_for(snapshot_payload, privacy_ctx, "member", mk)
                    if overview.on("intro")
                    else None
                ),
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
                "cards": [c for c in cards if blocks[c["id"]].active and not is_blank(c)],
            }
        )

    return bundles, mk_to_pid
