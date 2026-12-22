"""Mode 3: explain one event, one pair, or one period change from complete local context."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from app.ai.modes.common import (
    BASE_RULES,
    ItemOut,
    SectionBuilder,
    chat_request,
    parse_output,
    stat_lines,
)
from app.ai.pseudonymizer import Pseudonymizer
from app.domain.ai_models import AiRequest, AiSection, AiSlotConfig, SectionKind

_TASKS = {
    "event": "任务：说明这次群聊事件——起因、经过、分成几条话题、怎样收尾。写 2 到 4 段。",
    "pair": (
        "任务：说明两位成员在这些对话里怎样互动——常聊什么、谁先开口、怎样接话。写 2 到 3 段。"
        "只描述看得见的行为，不断定两人的真实关系。"
    ),
    "compare": (
        "任务：对照两个时段，说明群聊内容有哪些看得见的变化。写 2 到 4 段。"
        "不断言原因；统计差异只能引用给出的占位。"
    ),
    "section": "任务：依据这些对话，重写下面给出的一段文案。只写 1 段，换一种写法，不扩大结论。",
}
_FORMAT = """输出 JSON：{"sections":[{"title","text","evidence_ids":["m0001"],\
"quotes":[{"evidence_id","text"}],"inference":[]}]}"""


class _SectionsOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sections: list[ItemOut] = Field(min_length=1)


def build_request(
    config: AiSlotConfig,
    *,
    task: str,
    label: str,
    transcript: str,
    stats: Mapping[str, Mapping[str, str]],
    pseudo: Pseudonymizer,
    fingerprint: str,
    extra: str = "",
) -> AiRequest:
    parts = [f"对象：{label}"]
    if stats:
        parts.append(f"可用统计：\n{stat_lines(stats, pseudo)}")
    if extra:
        parts.append(extra)
    parts.append(f"对话：\n{transcript}")
    return chat_request(
        config,
        phase=task if task == "section" else "ondemand",
        system=f"{BASE_RULES}\n\n{_TASKS[task]}\n{_FORMAT}",
        user="\n\n".join(parts),
        fingerprint=fingerprint,
    )


def parse(raw: str, builder: SectionBuilder) -> list[AiSection]:
    return [
        builder.section(item.model_copy(update={"member": None}), SectionKind.INSIGHT)
        for item in parse_output(raw, _SectionsOut).sections[:6]
    ]


def parse_single(raw: str, builder: SectionBuilder, original: AiSection) -> AiSection:
    """One regenerated section that keeps the identity, slot, and subject of the original."""
    item = parse_output(raw, _SectionsOut).sections[0]
    fresh = builder.section(
        item.model_copy(update={"member": None}),
        original.kind,
        slot=original.slot,
        subject=original.subject_member_key,
    )
    return fresh.model_copy(
        update={
            "section_id": original.section_id,
            "title": fresh.title or original.title,
            "evidence_tier": original.evidence_tier,
            # A rewrite may add an inference mark, but never lose the one that required review.
            "inference": tuple(dict.fromkeys((*original.inference, *fresh.inference))),
        }
    )
