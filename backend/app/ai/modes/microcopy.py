"""Mode 1: one or two sentences about a single statistics card (no chat text is sent)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict

from app.ai.modes.common import ItemOut, SectionBuilder, chat_request, parse_output, stat_lines
from app.ai.pseudonymizer import Pseudonymizer
from app.domain.ai_models import AiRequest, AiSection, AiSlotConfig, SectionKind

TONES = {
    "yearbook": "温厚，像纸质纪念册的编者按",
    "editorial": "克制，像纪实刊物的图注",
    "neon": "轻快，带一点夜晚的霓虹感",
}

_SYSTEM = """你在为群聊回顾里的一张统计卡片写短评，外加一句可放在海报底部的结语。
必须遵守：
1. 只依据给出的统计项，不编造事件、原因或对话。
2. 不要自己写任何数字；提到数量时原样使用统计占位，例如 {{stat:group.valid_messages}}。
3. 成员只用给出的代号称呼，不评价性格、关系、动机或情绪。
4. comment 写一到两句；closing 写一句，不需要时留空字符串。
只输出 JSON：{"comment": "...", "closing": "..."}"""


class _MicrocopyOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    comment: str
    closing: str | None = ""


def build_request(
    config: AiSlotConfig,
    *,
    card_title: str,
    theme_id: str,
    stats: Mapping[str, Mapping[str, str]],
    terms: Sequence[str],
    pseudo: Pseudonymizer,
    fingerprint: str,
) -> AiRequest:
    parts = [
        f"卡片主题：{card_title}",
        f"语气：{TONES.get(theme_id, TONES['editorial'])}",
        f"可用统计：\n{stat_lines(stats, pseudo)}",
    ]
    if terms:
        parts.append(f"相关词语（按热度）：{'、'.join(pseudo.outbound(t) for t in terms)}")
    return chat_request(
        config,
        phase="microcopy",
        system=_SYSTEM,
        user="\n\n".join(parts),
        fingerprint=fingerprint,
    )


def parse(raw: str, builder: SectionBuilder, *, slot: str, subject: str | None) -> list[AiSection]:
    out = parse_output(raw, _MicrocopyOut)
    sections = [
        builder.section(
            ItemOut(text=out.comment), SectionKind.MICROCOPY, slot=slot, subject=subject
        )
    ]
    if (out.closing or "").strip():
        closing_slot = slot if subject else "poster"
        sections.append(
            builder.section(
                ItemOut(text=out.closing or ""),
                SectionKind.CLOSING,
                slot=closing_slot,
                subject=subject,
            )
        )
    return sections
