"""Compact data of the group poster. It follows the chapters: what is off there is off here."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.domain.recap_models import RecapModuleConfig
from app.recap import pools
from app.recap.blocks import Candidate, group_blocks
from app.recap.pools import metric_data
from app.recap.privacy_guard import LivePrivacyContext


def build_poster_summary(
    *,
    payload: Mapping[str, Any],
    modules: Sequence[RecapModuleConfig],
    privacy_ctx: LivePrivacyContext,
    embedded_assets: Mapping[str, str],
    selected_pins: list[dict[str, Any]],
    period_badge: str,
) -> dict[str, Any]:
    """Assemble the privacy-safe poster data shared by the PNG poster and its preview."""
    ov = metric_data(payload, "group.overview")
    funnel = ov.get("funnel") or {}

    def chosen(module_id: str, block_id: str, pool: list[Candidate], most: int) -> list[Candidate]:
        return group_blocks(modules, module_id).chosen(block_id, pool)[:most]

    speakers = chosen("group-overview", "speakers", pools.speakers(payload, privacy_ctx), 5)
    pairs = chosen("social-network", "pairs", pools.pairs(payload, privacy_ctx), 4)
    words = chosen("topics-words", "words", pools.words(payload, privacy_ctx), 8)
    stickers = chosen(
        "emotes-stickers", "stickers", pools.group_stickers(payload, embedded_assets), 6
    )
    return {
        "periodBadge": period_badge,
        "validMessages": int(funnel.get("valid_message_count", 0)),
        "speakerCount": int(ov.get("speaker_count", 0)),
        "activeDays": int(ov.get("active_days", 0)),
        "spanCalendarDays": int(ov.get("span_calendar_days", 0)),
        "peakHour": int(metric_data(payload, "time.rhythm").get("peak_hour", 0)),
        "topSpeakers": [{"name": c.label, "count": c.count} for c in speakers],
        "topPairs": [{"label": c.label, "count": c.count} for c in pairs],
        "topWords": [c.label for c in words],
        "topStickers": [
            {"md5": c.md5, "count": c.count, "dataUri": c.row["dataUri"]} for c in stickers
        ],
        "stickersPicked": group_blocks(modules, "emotes-stickers").picked("stickers"),
        "highlightTitles": [p["title"] for p in selected_pins[:3]],
    }
