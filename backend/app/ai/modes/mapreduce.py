"""Mode 2: per-period extraction (map), then one merged narrative (reduce)."""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai.modes.common import (
    BASE_RULES,
    ItemOut,
    QuoteOut,
    SectionBuilder,
    chat_request,
    parse_output,
    stat_lines,
)
from app.ai.pseudonymizer import Pseudonymizer
from app.ai.tokens import estimate_tokens
from app.domain.ai_models import (
    AiRequest,
    AiSection,
    AiSlotConfig,
    SectionKind,
    TheatreLine,
)
from app.domain.errors import AiDispatchError

THEATRE_STYLES = {
    "campus": "日系校园社团：黄昏的部室，一次没有正事的部活",
    "fantasy": "异世界酒馆：冒险者们在任务板前闲聊",
    "mecha": "近未来机库：出击前夜的通讯频道",
}

_MAP_TASK = """任务：阅读下面这一时段里的若干完整对话片段，提取之后写群史要用的素材。
输出 JSON：
{"events":[{"title","summary","evidence_ids","quotes":[{"evidence_id","text"}]}],
 "memes":[{"term","note","trend","evidence_ids"}],
 "highlights":[{"title","summary","evidence_ids","quotes"}],
 "member_notes":[{"member":"P01","note","evidence_ids"}],
 "atmosphere":{"text","evidence_ids"}}
events 最多 6 条，memes 最多 6 条，highlights 最多 4 条，member_notes 最多 6 条；没有就给空数组。
member_notes 只写看得见的发言行为，不评价性格。trend 用“出现”“流行”“回落”“再次出现”之一。"""

MAP_SYSTEM = f"{BASE_RULES}\n\n{_MAP_TASK}"

_REDUCE_FACTS = """任务：把各时段素材合并成一份群史。同一件事跨时段出现时合并成一条，\
并保留全部证据。
输出 JSON：
{"facts":{
  "keywords":[Item],      // 群关键词，最多 6 个，title 是词，text 说明它在群里指什么
  "atmosphere":Item,      // 氛围变化
  "stages":[Item],        // 阶段回顾，按时间先后
  "chronicle":[Item],     // 大事记，按时间先后，最多 10 条
  "memes":[Item],         // 梗的流行与消退，最多 6 条
  "roles":[Item],         // 群内角色，另带 member 字段；只能写名单里的成员
  "highlights":[Item],    // 名场面，最多 5 条，尽量带 quotes
  "closing":Item          // 结语，不下新的判断，evidence_ids 可空
}}
Item = {"title","text","evidence_ids":["m0001"],"quotes":[{"evidence_id","text"}],"inference":[]}"""

_AWARDS = """另外在顶层输出 "creative"，其中 "awards" 是趣味颁奖典礼，最多 6 项：
{"title":"奖项名","member":"P01","text":"颁奖词","evidence_ids":["m0001"]}
奖项要善意、有趣，来自看得见的发言行为；不拿外貌、收入、健康、感情开玩笑。只能颁给名单里的成员。"""

_THEATRE = """另外在顶层输出 "creative"，其中 "theatre" 是完全虚构的小剧场：
{"title","setting","lines":[{"speaker":"P01","text":"台词"}]}
世界观：<<STYLE>>
写 6 到 14 句台词。台词必须全部新编，不得照抄或改写聊天原话，也不要影射真实关系。"""


class _Lists(BaseModel):
    model_config = ConfigDict(extra="ignore")

    @field_validator("*", mode="before")
    @classmethod
    def _null_is_default(cls, value: Any, info: Any) -> Any:
        if value is None and info.field_name not in {"atmosphere", "closing", "theatre"}:
            return []
        return value


class _MapItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = ""
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)
    quotes: list[QuoteOut] = Field(default_factory=list)


class _MapMeme(BaseModel):
    model_config = ConfigDict(extra="ignore")

    term: str
    note: str = ""
    trend: str = ""
    evidence_ids: list[str] = Field(default_factory=list)


class _MapMember(BaseModel):
    model_config = ConfigDict(extra="ignore")

    member: str
    note: str
    evidence_ids: list[str] = Field(default_factory=list)


class MapOut(_Lists):
    events: list[_MapItem] = Field(default_factory=list)
    memes: list[_MapMeme] = Field(default_factory=list)
    highlights: list[_MapItem] = Field(default_factory=list)
    member_notes: list[_MapMember] = Field(default_factory=list)
    atmosphere: ItemOut | None = None


class _Facts(_Lists):
    keywords: list[ItemOut] = Field(default_factory=list)
    atmosphere: ItemOut | None = None
    stages: list[ItemOut] = Field(default_factory=list)
    chronicle: list[ItemOut] = Field(default_factory=list)
    memes: list[ItemOut] = Field(default_factory=list)
    roles: list[ItemOut] = Field(default_factory=list)
    highlights: list[ItemOut] = Field(default_factory=list)
    closing: ItemOut | None = None


class _Line(BaseModel):
    speaker: str
    text: str


class _Theatre(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = ""
    setting: str = ""
    lines: list[_Line] = Field(default_factory=list)


class _Creative(_Lists):
    awards: list[ItemOut] = Field(default_factory=list)
    theatre: _Theatre | None = None


class _TheatreOnly(BaseModel):
    model_config = ConfigDict(extra="ignore")

    creative: _Creative


class ReduceOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    facts: _Facts
    creative: _Creative | None = None


def theatre_style(options: Mapping[str, Any]) -> str:
    custom = str(options.get("theatre_world") or "").strip()
    return custom or THEATRE_STYLES.get(str(options.get("theatre_style")), THEATRE_STYLES["campus"])


def _style_text(options: Mapping[str, Any], pseudo: Pseudonymizer) -> str:
    """The world setting is user input, so it is cleaned exactly like chat text."""
    return pseudo.outbound(pseudo.canonical(theatre_style(options)))


def build_map_request(
    config: AiSlotConfig, *, label: str, transcript: str, fingerprint: str
) -> AiRequest:
    return chat_request(
        config,
        phase="map",
        system=MAP_SYSTEM,
        user=f"时段：{label}\n\n{transcript}",
        fingerprint=fingerprint,
    )


def reduce_system(options: Mapping[str, Any]) -> str:
    parts = [BASE_RULES, _REDUCE_FACTS]
    if options.get("awards"):
        parts.append(_AWARDS)
    if options.get("theatre"):
        parts.append(_THEATRE)
    return "\n\n".join(parts)


def build_reduce_request(
    config: AiSlotConfig,
    *,
    map_results: Sequence[tuple[str, Mapping[str, Any]]],
    stats: Mapping[str, Mapping[str, str]],
    eligible_codes: Sequence[str],
    options: Mapping[str, Any],
    pseudo: Pseudonymizer,
    fingerprint: str,
) -> tuple[AiRequest, int]:
    """Build the merge request. Returns it with the number of map items that did not fit."""
    system = reduce_system(options)
    if options.get("theatre"):
        system = system.replace("<<STYLE>>", _style_text(options, pseudo))
    roster = "、".join(eligible_codes) or "无，roles 与 awards 请给空数组"
    head = (
        f"可用统计：\n{stat_lines(stats, pseudo)}\n\n"
        f"可以写进人物志或颁奖的成员：{roster}\n\n"
        "各时段素材：\n"
    )
    room = config.max_input_tokens - estimate_tokens(system) - estimate_tokens(head)

    # Take items round by round across periods, so a tight budget thins every period evenly.
    order = ("events", "highlights", "memes", "member_notes")
    kept: list[dict[str, Any]] = [
        {"period": label, **({"atmosphere": r["atmosphere"]} if r.get("atmosphere") else {})}
        for label, r in map_results
    ]
    room -= estimate_tokens(json.dumps(kept, ensure_ascii=False))
    dropped = 0
    depth = max((len(r.get(k) or []) for _, r in map_results for k in order), default=0)
    for rank in range(depth):
        for key in order:
            for slot, (_label, result) in zip(kept, map_results, strict=True):
                items = result.get(key) or []
                if rank >= len(items):
                    continue
                cost = estimate_tokens(json.dumps(items[rank], ensure_ascii=False)) + 2
                if cost > room:
                    dropped += 1
                    continue
                room -= cost
                slot.setdefault(key, []).append(items[rank])
    user = head + json.dumps(kept, ensure_ascii=False, separators=(",", ":"))
    return (
        chat_request(config, phase="reduce", system=system, user=user, fingerprint=fingerprint),
        dropped,
    )


def parse_map(raw: str, pseudo: Pseudonymizer, allowed: Collection[str]) -> dict[str, Any]:
    """Validate one map answer and keep only what may be sent on to the reduce model.

    Text is cleaned again. Ids and member codes are not text: they must be ones this batch was
    given, everything else is dropped. An item without any valid evidence is dropped too.
    """
    out = parse_output(raw, MapOut)
    codes = set(pseudo.codes.values())

    def text(value: str) -> str:
        return pseudo.outbound(pseudo.scrub(pseudo.inbound(value)))

    def item(row: BaseModel) -> dict[str, Any] | None:
        data = row.model_dump(mode="json", exclude_none=True)
        ids = (str(i).strip().strip("[]") for i in data.get("evidence_ids", []))
        evidence = [i for i in dict.fromkeys(ids) if i in allowed]
        if not evidence:
            return None
        clean: dict[str, Any] = {"evidence_ids": evidence}
        for key, value in data.items():
            if key == "member":
                if value.strip() not in codes:
                    return None
                clean[key] = value.strip()
            elif key == "quotes":
                clean[key] = [
                    {"evidence_id": q["evidence_id"].strip().strip("[]"), "text": text(q["text"])}
                    for q in value
                    if q["evidence_id"].strip().strip("[]") in allowed
                ]
            elif key == "inference":
                clean[key] = [i for i in value if i in {"relation", "motive", "emotion"}]
            elif key != "evidence_ids":
                clean[key] = text(value)
        return clean

    result: dict[str, Any] = {}
    for key in ("events", "memes", "highlights", "member_notes"):
        result[key] = [c for row in getattr(out, key) if (c := item(row)) is not None]
    mood = out.atmosphere.model_copy(update={"member": None}) if out.atmosphere else None
    if mood is not None and (clean_mood := item(mood)) is not None:
        result["atmosphere"] = clean_mood
    given = any(getattr(out, key) for key in result) or out.atmosphere is not None
    if not out.model_fields_set or (given and not any(result.values())):
        raise AiDispatchError(
            "模型没有给出带有效证据的内容", details={"category": "INVALID_MODEL_OUTPUT"}
        )
    return result


def build_theatre_request(
    config: AiSlotConfig,
    *,
    codes: Sequence[str],
    options: Mapping[str, Any],
    pseudo: Pseudonymizer,
    fingerprint: str,
) -> AiRequest:
    """Rewrite only the fictional scene; no chat text is needed for it."""
    return chat_request(
        config,
        phase="theatre",
        system=f"{BASE_RULES}\n\n{_THEATRE}".replace("<<STYLE>>", _style_text(options, pseudo)),
        user=f"出场人物可从这些代号里选：{'、'.join(codes[:12])}\n请换一个新的场景。",
        fingerprint=fingerprint,
    )


def parse_theatre(raw: str, builder: SectionBuilder, original: AiSection) -> AiSection:
    creative = parse_output(raw, _TheatreOnly).creative
    if creative.theatre is None or not creative.theatre.lines:
        return original.model_copy(update={"text": "unknown", "lines": ()})
    fresh = _theatre_section(creative.theatre, builder)
    return fresh.model_copy(update={"section_id": original.section_id})


def _theatre_section(t: _Theatre, builder: SectionBuilder) -> AiSection:
    base = builder.section(ItemOut(title=t.title, text=t.setting), SectionKind.THEATRE)
    return base.model_copy(
        update={
            "lines": tuple(
                TheatreLine(speaker=builder.text(x.speaker), text=builder.text(x.text))
                for x in t.lines
            )
        }
    )


def parse_reduce(raw: str, builder: SectionBuilder, options: Mapping[str, Any]) -> list[AiSection]:
    out = parse_output(raw, ReduceOut)
    f = out.facts
    sections = [
        builder.section(item, kind)
        for kind, items in (
            (SectionKind.KEYWORD, f.keywords),
            (SectionKind.ATMOSPHERE, [f.atmosphere] if f.atmosphere else []),
            (SectionKind.STAGE, f.stages),
            (SectionKind.CHRONICLE, f.chronicle),
            (SectionKind.MEME, f.memes),
            (SectionKind.ROLE, f.roles),
            (SectionKind.HIGHLIGHT, f.highlights),
            (SectionKind.CLOSING, [f.closing] if f.closing else []),
        )
        for item in items
        # Only role items may name a subject; a stray `member` elsewhere is ignored.
        for item in [item if kind == SectionKind.ROLE else item.model_copy(update={"member": None})]
    ]
    creative = out.creative
    if creative and options.get("awards"):
        sections.extend(builder.section(a, SectionKind.AWARD) for a in creative.awards)
    if creative and creative.theatre and creative.theatre.lines and options.get("theatre"):
        sections.append(_theatre_section(creative.theatre, builder))
    return sections
