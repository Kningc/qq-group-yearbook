"""What the editor can switch and choose from. Workbench only: never part of a shared bundle."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.recap_models import RecapPlan
from app.recap import pools
from app.recap.blocks import (
    GROUP_BLOCKS,
    PERSONAL_BLOCKS,
    PERSONAL_TITLES,
    BlockSpec,
    Candidate,
    group_blocks,
    personal_blocks,
)
from app.recap.privacy_guard import LivePrivacyContext


@dataclass(frozen=True)
class BlockChoices:
    """One switchable part and its candidates."""

    spec: BlockSpec
    candidates: tuple[Candidate, ...] = ()


@dataclass(frozen=True)
class CardChoices:
    """All parts of one chapter."""

    card_id: str
    title: str
    blocks: tuple[BlockChoices, ...]


@dataclass(frozen=True)
class PlanChoices:
    """Every chapter's parts, and whether newer statistics would offer more candidates."""

    cards: tuple[CardChoices, ...]
    outdated: bool = False


Pools = Mapping[tuple[str, str], Sequence[Candidate]]


def _group_pools(payload: Mapping[str, Any], ctx: LivePrivacyContext, plan: RecapPlan) -> Pools:
    allow_quotes = plan.privacy_options.allow_selected_quotes
    return {
        ("group-overview", "speakers"): pools.speakers(payload, ctx),
        ("topics-words", "words"): pools.words(payload, ctx),
        ("topics-words", "rising"): pools.rising_words(payload, ctx),
        ("memes-repeats", "phrases"): pools.phrases(payload, ctx),
        ("memes-repeats", "chains"): pools.repeat_chains(payload, ctx, allow_quotes=allow_quotes),
        ("emotes-stickers", "stickers"): pools.group_stickers(payload),
        ("emotes-stickers", "emojis"): pools.group_emojis(payload),
        ("social-network", "pairs"): pools.pairs(payload, ctx),
        ("events-highlights", "moments"): pools.moments(payload, ctx, allow_quotes=allow_quotes),
        ("group-records", "revivals"): pools.revivals(payload, ctx),
    }


def _personal_pools(payload: Mapping[str, Any], ctx: LivePrivacyContext, member_key: str) -> Pools:
    return {
        ("personal-vocab", "words"): pools.personal_words(payload, ctx, member_key),
        ("personal-emotes", "stickers"): pools.personal_stickers(payload, member_key),
        ("personal-emotes", "emojis"): pools.personal_emojis(payload, member_key),
        ("personal-partners", "partners"): (
            pools.personal_partners(payload, ctx).get(member_key, [])
        ),
    }


def _cards(
    blocks: Mapping[str, Sequence[BlockSpec]], titles: Mapping[str, str], found: Pools
) -> list[CardChoices]:
    return [
        CardChoices(
            card_id=card_id,
            title=titles.get(card_id, ""),
            blocks=tuple(
                BlockChoices(spec, tuple(found.get((card_id, spec.id), ()))) for spec in specs
            ),
        )
        for card_id, specs in blocks.items()
    ]


def group_choices(
    plan: RecapPlan, payload: Mapping[str, Any], ctx: LivePrivacyContext
) -> list[CardChoices]:
    titles = {m.id: m.title for m in plan.modules}
    return _cards(GROUP_BLOCKS, titles, _group_pools(payload, ctx, plan))


def personal_choices(
    payload: Mapping[str, Any], ctx: LivePrivacyContext, member_key: str
) -> list[CardChoices]:
    return _cards(PERSONAL_BLOCKS, PERSONAL_TITLES, _personal_pools(payload, ctx, member_key))


def _removed(kept: Sequence[Candidate], pool: Sequence[Candidate], shown: int) -> set[str]:
    """Labels that would be in the report if the user had not taken them out."""
    keys = {c.key for c in kept}
    return {c.label for c in pool[:shown] if c.key not in keys and len(c.label) > 1}


def _text(row: Mapping[str, Any]) -> str:
    parts = [row.get("title"), row.get("text")]
    parts += [q.get("text") for q in row.get("quotes") or []]
    parts += [x.get("text") for x in row.get("lines") or []]
    return "\n".join(str(p) for p in parts if p)


def removed_content_flags(
    plan: RecapPlan,
    payload: Mapping[str, Any],
    ctx: LivePrivacyContext,
    ai_rows: Sequence[Mapping[str, Any]],
    personal_bundles: Sequence[Mapping[str, Any]],
    member_to_person: Mapping[str, str],
) -> list[str]:
    """Reminders about AI copy that still mentions something the user took out."""
    if not ai_rows:
        return []
    flags: list[str] = []

    def check(removed: set[str], rows: Sequence[Mapping[str, Any]], owner: str) -> None:
        for label in sorted(removed):
            if any(label in _text(row) for row in rows):
                flags.append(f"{owner} AI 文案提到了你去掉的“{label}”，请看看要不要改")

    shared = [r for r in ai_rows if r.get("slot") != "personal"]
    for (card_id, block_id), pool in _group_pools(payload, ctx, plan).items():
        blocks = group_blocks(plan.modules, card_id)
        if blocks.picked(block_id):
            kept = blocks.preferred(block_id, pool)
            check(_removed(kept, pool, blocks.specs[block_id].shown), shared, "")

    people = {str(p["personId"]): p for p in personal_bundles}
    for member_key in plan.personal.picks:
        person = people.get(member_to_person.get(member_key, ""))
        rows = person.get("aiSections") if person is not None else None
        if person is None or not rows:
            continue
        for (card_id, block_id), pool in _personal_pools(payload, ctx, member_key).items():
            blocks = personal_blocks(plan.personal, card_id, member_key)
            if blocks.picked(block_id):
                kept = blocks.preferred(block_id, pool)
                removed = _removed(kept, pool, blocks.specs[block_id].shown)
                check(removed, rows, f"{person['displayName']}的")
    return [flag.strip() for flag in flags]
