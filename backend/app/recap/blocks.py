"""The parts of every report chapter, and what the user's switches and choices leave of them."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from app.domain.recap_models import RecapBlockConfig, RecapModuleConfig, RecapPersonalConfig

#: `switch` is on or off, `pick` has candidates to choose from, `top` shows the first few people.
BlockKind = Literal["switch", "pick", "top"]


@dataclass(frozen=True)
class BlockSpec:
    """One switchable part of a chapter."""

    id: str
    label: str
    kind: BlockKind = "switch"
    #: Entries shown by default, which is also the most a `pick` block accepts.
    shown: int = 0
    #: Candidates offered to the user.
    pool: int = 0


@dataclass(frozen=True)
class Candidate:
    """One entry a block can show. `row` is exactly what the card gets."""

    key: str
    label: str
    count: int
    row: dict[str, Any]
    extra: str = ""
    md5: str | None = None


_LEAD = BlockSpec("lead", "开头那句话")
_NUMBERS = BlockSpec("numbers", "几个数字")

GROUP_BLOCKS: dict[str, tuple[BlockSpec, ...]] = {
    "group-overview": (
        _LEAD,
        BlockSpec("story", "AI 写的群史"),
        _NUMBERS,
        BlockSpec("speakers", "说话最多的群友", "top", 8, 15),
    ),
    "time-rhythm": (
        _LEAD,
        _NUMBERS,
        BlockSpec("hourly", "一天里的每个小时"),
        BlockSpec("heatmap", "一周的热力图"),
        BlockSpec("daily", "每天的消息数"),
        BlockSpec("segments", "分成几段"),
    ),
    "topics-words": (
        _LEAD,
        BlockSpec("words", "提到最多的词", "pick", 15, 40),
        BlockSpec("rising", "最近越聊越多的词", "pick", 6, 15),
    ),
    "memes-repeats": (
        _LEAD,
        BlockSpec("phrases", "群梗短句", "pick", 10, 30),
        BlockSpec("chains", "复读接龙", "pick", 6, 18),
    ),
    "emotes-stickers": (
        _LEAD,
        _NUMBERS,
        BlockSpec("stickers", "表情包", "pick", 12, 18),
        BlockSpec("emojis", "emoji", "pick", 8, 18),
    ),
    "social-network": (_LEAD, _NUMBERS, BlockSpec("pairs", "互动最多的两个人", "top", 10, 15)),
    "events-highlights": (_LEAD, BlockSpec("moments", "热闹时刻", "pick", 5, 12)),
    "group-records": (_LEAD, _NUMBERS, BlockSpec("revivals", "最会打破沉默的人", "top", 6, 10)),
    "annual-comparison": (_LEAD, BlockSpec("monthly", "每个月的消息数")),
    "epilogue": (),
}

PERSONAL_BLOCKS: dict[str, tuple[BlockSpec, ...]] = {
    "personal-overview": (
        _LEAD,
        BlockSpec("intro", "AI 写的小传"),
        _NUMBERS,
        BlockSpec("weeks", "每周的起伏"),
    ),
    "personal-rhythm": (_LEAD, BlockSpec("hourly", "一天里的每个小时")),
    "personal-vocab": (_LEAD, BlockSpec("words", "常挂在嘴边的词", "pick", 10, 20)),
    "personal-emotes": (
        _LEAD,
        BlockSpec("stickers", "表情包", "pick", 6, 18),
        BlockSpec("emojis", "emoji", "pick", 6, 18),
    ),
    "personal-partners": (_LEAD, BlockSpec("partners", "互动最多的群友", "top", 6, 10)),
    "personal-behavior-card": (_LEAD, BlockSpec("letters", "四个字母的说明")),
}

PERSONAL_TITLES: dict[str, str] = {
    "personal-overview": "说了多少",
    "personal-rhythm": "什么时候在群里",
    "personal-vocab": "常挂在嘴边的词",
    "personal-emotes": "常用的表情",
    "personal-partners": "和谁聊得最多",
    "personal-behavior-card": "聊天习惯四字母",
}


@dataclass(frozen=True)
class CardBlocks:
    """The user's settings for the parts of one chapter."""

    specs: Mapping[str, BlockSpec]
    config: Mapping[str, RecapBlockConfig] = field(default_factory=dict)
    #: False when the whole chapter is off, so that posters leave its content out as well.
    active: bool = True

    def on(self, block_id: str) -> bool:
        cfg = self.config.get(block_id)
        return self.active and (cfg is None or cfg.enabled)

    def picked(self, block_id: str) -> bool:
        """Whether the user chose the content instead of leaving it to the ranking."""
        cfg = self.config.get(block_id)
        return cfg is not None and cfg.picks is not None

    def preferred(self, block_id: str, pool: Sequence[Candidate]) -> list[Candidate]:
        """The chosen candidates, or the first few by default, whether or not the block is on."""
        spec = self.specs[block_id]
        cfg = self.config.get(block_id) or RecapBlockConfig()
        if spec.kind == "top":
            return list(pool[: max(1, min(cfg.limit or spec.shown, spec.pool))])
        if cfg.picks is None:
            return list(pool[: spec.shown])
        wanted = set(cfg.picks)
        return [c for c in pool if c.key in wanted][: spec.shown]

    def chosen(self, block_id: str, pool: Sequence[Candidate]) -> list[Candidate]:
        return self.preferred(block_id, pool) if self.on(block_id) else []

    def rows(self, block_id: str, pool: Sequence[Candidate]) -> list[dict[str, Any]]:
        """Card rows of the chosen candidates, numbered in the order they appear."""
        return [
            {**c.row, "rank": idx} if "rank" in c.row else c.row
            for idx, c in enumerate(self.chosen(block_id, pool), start=1)
        ]

    def picked_ids(self) -> list[str]:
        return [block_id for block_id in self.specs if self.picked(block_id)]


def _by_id(specs: Sequence[BlockSpec]) -> dict[str, BlockSpec]:
    return {spec.id: spec for spec in specs}


def group_blocks(modules: Sequence[RecapModuleConfig], module_id: str) -> CardBlocks:
    mod = next((m for m in modules if m.id == module_id), None)
    return CardBlocks(
        specs=_by_id(GROUP_BLOCKS.get(module_id, ())),
        config=mod.blocks if mod is not None else {},
        active=mod is not None and mod.enabled and not mod.auto_omitted,
    )


def personal_blocks(config: RecapPersonalConfig, card_id: str, member_key: str) -> CardBlocks:
    """Switches come from the shared layout, choices from the member's own page."""
    card = config.cards.get(card_id)
    settings = dict(card.blocks) if card is not None else {}
    mine = config.picks.get(member_key) or {}
    for spec in PERSONAL_BLOCKS[card_id]:
        shared = settings.get(spec.id) or RecapBlockConfig()
        settings[spec.id] = shared.model_copy(
            update={"picks": mine.get(f"{card_id}/{spec.id}") if spec.kind == "pick" else None}
        )
    return CardBlocks(
        specs=_by_id(PERSONAL_BLOCKS[card_id]),
        config=settings,
        active=card is None or card.enabled,
    )


_CONTENT_FIELDS = (
    "summaryText",
    "note",
    "aiCopy",
    "aiSections",
    "story",
    "kpis",
    "series",
    "heatmap24x7",
    "dailySeries",
    "segments",
    "rankings",
    "risingTerms",
    "repeatChains",
    "stickers",
    "highlights",
    "trajectory",
    "behaviorCard",
)


def is_blank(card: Mapping[str, Any]) -> bool:
    """A chapter with every part switched off would be a lone heading."""
    return card.get("availability") in ("OK", "VALID_ZERO") and not any(
        card.get(name) for name in _CONTENT_FIELDS
    )
