"""What the AI sees of a report when it helps to put one together: candidates, not chat."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.ai.pseudonymizer import Pseudonymizer
from app.domain.ai_models import AiKind
from app.domain.enums import SnapshotStatus
from app.domain.errors import DomainError, FrozenPlanError
from app.domain.ids import PlanId
from app.domain.moments import moment_target
from app.domain.placeholders import member_token
from app.domain.recap_models import RecapPlan
from app.recap.blocks import Candidate
from app.recap.choices import CardChoices
from app.services.ai_note_service import AiNoteService
from app.services.studio_service import StudioService

MAX_PEOPLE = 16


@dataclass(frozen=True)
class ReportSheet:
    """Text for the model, and how its short ids map back to candidates and members."""

    text: str
    info: dict[str, Any]


class ReportMaterial:
    def __init__(self, *, studio: StudioService, notes: AiNoteService) -> None:
        self._studio = studio
        self._notes = notes

    def build(self, plan_id: str, dataset_id: str, pseudo: Pseudonymizer) -> ReportSheet:
        """The whole report: candidates of every chapter and the people who may get an award."""
        plan = self._draft(plan_id, dataset_id)
        preview = self._studio.build_plan_preview(plan.plan_id)
        terms = {n.target_id: n for n in self._notes.usable(dataset_id, AiKind.TERM)}
        people = {n.target_id: n for n in self._notes.usable(dataset_id, AiKind.MEMBER)}
        moments = {n.target_id: n for n in self._notes.usable(dataset_id, AiKind.MOMENT)}
        pictures = self._notes.captions(str(plan.group_id))

        def about(card_id: str, c: Candidate) -> str | None:
            if card_id == "topics-words" and pseudo.scrub(c.label) != c.label:
                return None  # somebody's name: it would arrive as a code
            if (moment := moments.get(moment_target(c.key))) is not None:
                return pseudo.outbound(moment.current.text)
            if c.key in terms:
                note = terms[c.key].current
                return pseudo.outbound(note.text) if note.keep else None
            return pictures.get(c.md5) if c.md5 else ""

        out = [f"时间范围：{preview.bundle.period_label}"]
        info = _chapters(
            out, self._studio.get_plan_choices(plan.plan_id).cards, preview.bundle.cards, about
        )
        codes: dict[str, str] = {}
        out.append("\n可以颁奖的人：")
        for option in preview.member_options[:MAX_PEOPLE]:
            code = pseudo.codes.get(option.member_key)
            if code is None:
                continue
            codes[code] = option.member_key
            note = people.get(option.member_key)
            who = pseudo.outbound(f"{note.current.title}。{note.current.text}") if note else ""
            out.append(f"  {member_token(option.member_key)} {who}")
        return ReportSheet("\n".join(out), {**info, "people": codes})

    def pages(
        self,
        plan_id: str,
        dataset_id: str,
        members: Sequence[str],
        pseudo: Pseudonymizer,
        examples: Callable[[str, str], Sequence[str]],
    ) -> list[ReportSheet]:
        """One sheet for each member's page; `examples` finds what the member said with a word."""
        plan = self._draft(plan_id, dataset_id)
        preview = self._studio.build_plan_preview(plan.plan_id)
        ids = {o.member_key: o.person_id for o in preview.member_options}
        bundles = {str(p["personId"]): p for p in preview.bundle.personal_bundles}
        portraits = {n.target_id: n for n in self._notes.usable(dataset_id, AiKind.MEMBER)}
        pictures = self._notes.captions(str(plan.group_id))
        sheets: list[ReportSheet] = []
        for member_key in members:
            person = bundles.get(ids.get(member_key, ""))
            if person is None:
                raise DomainError("这位成员没有个人页，可能已经隐藏，或者报告关掉了个人回顾")

            def about(card_id: str, c: Candidate, owner: str = member_key) -> str | None:
                if c.md5:
                    return pictures.get(c.md5)
                if card_id != "personal-vocab":
                    return ""
                if pseudo.scrub(c.label) != c.label:
                    return None
                return "".join(f"\n    {line}" for line in examples(owner, c.key))

            out = [
                f"时间范围：{preview.bundle.period_label}",
                f"这一页的主人：{member_token(member_key)}",
            ]
            if (portrait := portraits.get(member_key)) is not None:
                told = f"{portrait.current.title}。{portrait.current.text}"
                out.append(f"已经写好的小传：{pseudo.outbound(told)}")
            choices = self._studio.get_plan_choices(plan.plan_id, member_key=member_key).cards
            info = _chapters(out, choices, person["cards"], about)
            sheets.append(ReportSheet("\n".join(out), info))
        return sheets

    def _draft(self, plan_id: str, dataset_id: str) -> RecapPlan:
        plan = self._studio.get_plan(PlanId(plan_id))
        if plan.status == SnapshotStatus.FROZEN:
            raise FrozenPlanError("已冻结的报告不能再改内容，请新建一份")
        if str(plan.dataset_id) != dataset_id:
            raise DomainError("报告和当前的数据集不是同一个")
        return plan


def _chapters(
    out: list[str],
    choices: Sequence[CardChoices],
    cards: Sequence[Mapping[str, Any]],
    about: Callable[[str, Candidate], str | None],
) -> dict[str, Any]:
    """Describe the chapters on show. `about` says more on a candidate, or None to leave it out."""
    on_show = {str(c["id"]): c for c in cards}
    blocks: dict[str, dict[str, Any]] = {}
    chapters: list[str] = []
    for card in choices:
        shown = on_show.get(card.card_id)
        if shown is None or card.card_id == "epilogue":
            continue
        chapters.append(card.card_id)
        out.append(f"\n章 {card.card_id}「{card.title}」{shown.get('summaryText') or ''}")
        for kpi in shown.get("kpis") or []:
            out.append(f"  {kpi['label']}：{kpi['value']}")
        if letters := shown.get("mbti"):
            out.append(f"  {letters['code']}：{letters['text']}")
        for block in card.blocks:
            if not block.candidates:
                continue
            if block.spec.kind != "pick":
                names = "、".join(c.label for c in block.candidates[:6])
                out.append(f"  {block.spec.label}：{names}")
                continue
            ids: dict[str, str] = {}
            lines: list[str] = []
            for c in block.candidates:
                told = about(card.card_id, c)
                if told is None:
                    continue
                key = f"{len(blocks) + 1}-{len(ids) + 1}"
                ids[key] = c.key
                if told.startswith("\n"):  # what was said follows on lines of its own
                    lines.append(f"  {key} {c.label}{told}")
                else:
                    detail = "；".join(x for x in (c.extra, told) if x)
                    lines.append(f"  {key} {c.label}（{detail}）")
            if ids:
                name = f"{card.card_id}/{block.spec.id}"
                blocks[name] = {"ids": ids, "most": block.spec.shown}
                out.append(f"  块 {name}（{block.spec.label}），最多 {block.spec.shown} 条：")
                out.extend(lines)
    return {"blocks": blocks, "chapters": chapters}
