"""What the AI sees of a report when it helps to put one together: candidates, not chat."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.ai.pseudonymizer import Pseudonymizer
from app.domain.ai_models import AiKind
from app.domain.enums import SnapshotStatus
from app.domain.errors import DomainError, FrozenPlanError
from app.domain.ids import PlanId
from app.domain.moments import moment_target
from app.domain.placeholders import member_token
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
        plan = self._studio.get_plan(PlanId(plan_id))
        if plan.status == SnapshotStatus.FROZEN:
            raise FrozenPlanError("已冻结的报告不能再改内容，请新建一份")
        if str(plan.dataset_id) != dataset_id:
            raise DomainError("报告和当前的数据集不是同一个")
        preview = self._studio.build_plan_preview(plan.plan_id)
        cards = {str(c["id"]): c for c in preview.bundle.cards}
        terms = {n.target_id: n for n in self._notes.usable(dataset_id, AiKind.TERM)}
        people = {n.target_id: n for n in self._notes.usable(dataset_id, AiKind.MEMBER)}
        moments = {n.target_id: n for n in self._notes.usable(dataset_id, AiKind.MOMENT)}
        pictures = self._notes.captions(str(plan.group_id))

        out = [f"时间范围：{preview.bundle.period_label}"]
        blocks: dict[str, dict[str, Any]] = {}
        chapters: list[str] = []
        for card in self._studio.get_plan_choices(plan.plan_id).cards:
            shown = cards.get(card.card_id)
            if shown is None or card.card_id == "epilogue":
                continue
            chapters.append(card.card_id)
            out.append(f"\n章 {card.card_id}「{card.title}」{shown.get('summaryText') or ''}")
            for kpi in shown.get("kpis") or []:
                out.append(f"  {kpi['label']}：{kpi['value']}")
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
                    told = ""
                    if card.card_id == "topics-words" and pseudo.scrub(c.label) != c.label:
                        continue  # somebody's name: it would arrive as a code
                    if (moment := moments.get(moment_target(c.key))) is not None:
                        told = pseudo.outbound(moment.current.text)
                    elif c.key in terms:
                        if not terms[c.key].current.keep:
                            continue
                        told = pseudo.outbound(terms[c.key].current.text)
                    elif c.md5:
                        if c.md5 not in pictures:
                            continue
                        told = pictures[c.md5]
                    key = f"{len(blocks) + 1}-{len(ids) + 1}"
                    ids[key] = c.key
                    detail = "；".join(x for x in (c.extra, told) if x)
                    lines.append(f"  {key} {c.label}（{detail}）")
                if ids:
                    name = f"{card.card_id}/{block.spec.id}"
                    blocks[name] = {"ids": ids, "most": block.spec.shown}
                    out.append(f"  块 {name}（{block.spec.label}），最多 {block.spec.shown} 条：")
                    out.extend(lines)

        codes: dict[str, str] = {}
        out.append("\n可以颁奖的人：")
        for option in preview.member_options[:MAX_PEOPLE]:
            code = pseudo.codes.get(option.member_key)
            if code is None:
                continue
            codes[code] = option.member_key
            note = people.get(option.member_key)
            about = pseudo.outbound(f"{note.current.title}。{note.current.text}") if note else ""
            out.append(f"  {member_token(option.member_key)} {about}")
        return ReportSheet(
            "\n".join(out), {"blocks": blocks, "chapters": chapters, "people": codes}
        )
