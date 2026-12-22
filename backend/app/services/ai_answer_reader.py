"""Turns raw model answers of one batch into validated local results."""

from __future__ import annotations

from typing import Any

from app.ai.modes import mapreduce, microcopy, ondemand
from app.ai.modes.common import SectionBuilder
from app.ai.pseudonymizer import Pseudonymizer
from app.domain.ai_models import AiBatch, AiMode, AiRun, AiSection, SectionKind
from app.domain.errors import AiDispatchError
from app.services.ai_material import AiMaterialLoader
from app.services.vlm_service import VlmService


class AiAnswerReader:
    def __init__(self, *, material: AiMaterialLoader, vlm: VlmService) -> None:
        self._material = material
        self._vlm = vlm

    def pseudo(self, run: AiRun) -> Pseudonymizer:
        members = self._material.members(run.dataset_id)
        return Pseudonymizer(members, codes=run.context.get("codes"))

    def accept(self, run: AiRun, batch: AiBatch, raw: str) -> dict[str, Any]:
        """Validate the structure right away, so a malformed answer can be retried."""
        if batch.phase == "vlm":
            return self._vlm.store(run, batch, raw)
        if batch.phase == "map":
            return mapreduce.parse_map(raw, self.pseudo(run), batch.request.evidence.keys())
        if not self.sections(run, batch, raw):
            raise AiDispatchError(
                "模型没有给出任何段落", details={"category": "INVALID_MODEL_OUTPUT"}
            )
        return {"raw": raw}

    def sections(self, run: AiRun, batch: AiBatch, raw: str) -> list[AiSection]:
        builder = SectionBuilder(self.pseudo(run), batch.request.evidence)
        if batch.phase == "microcopy":
            sections = microcopy.parse(
                raw,
                builder,
                slot=str(batch.coverage["slot"]),
                subject=batch.coverage.get("subject"),
            )
            # A poster has room for one closing line: the first card provides it.
            return sections if batch.seq == 1 else [s for s in sections if s.slot != "poster"]
        if batch.phase == "reduce":
            return mapreduce.parse_reduce(raw, builder, run.options)
        if run.mode == AiMode.REGENERATE:
            original = AiSection.model_validate(run.options["section"])
            if original.kind == SectionKind.THEATRE:
                return [mapreduce.parse_theatre(raw, builder, original)]
            return [ondemand.parse_single(raw, builder, original)]
        return ondemand.parse(raw, builder)
