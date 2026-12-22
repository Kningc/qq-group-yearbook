"""The one place where generated copy is checked: creation, edits, rewrites, and attaching."""

from __future__ import annotations

from collections.abc import Sequence

from app.ai.verifier import SectionVerifier
from app.domain.ai_models import (
    AiArtifact,
    AiIssue,
    AiSection,
    SectionStatus,
    has_reliable_evidence,
)
from app.domain.errors import AiContentError
from app.services.ai_material import AiMaterialLoader, AiScope

LEGACY_MESSAGE = "这份文案由旧版本生成，无法确认模型读过哪些消息，请重新生成整份文案"


def require_reliable(artifact: AiArtifact) -> None:
    if not has_reliable_evidence(artifact.task_version):
        raise AiContentError(LEGACY_MESSAGE)


class ArtifactVerifier:
    def __init__(self, material: AiMaterialLoader) -> None:
        self._material = material

    def verify(self, artifact: AiArtifact, sections: Sequence[AiSection]) -> tuple[AiSection, ...]:
        """Apply today's rules to today's data. Human decisions on the sections are kept."""
        if (artifact.scope.get("options") or {}).get("target") == "pair":
            # A pair reading always describes a relationship. Marking it here covers the first
            # draft, every edit, and every rewrite.
            sections = [
                s.model_copy(update={"inference": tuple(dict.fromkeys((*s.inference, "relation")))})
                for s in sections
            ]
        ctx = self._material.verify_context(
            artifact.dataset_id,
            authorized=artifact.authorized_msg_ids,
            stat_keys=artifact.stats.keys(),
            scope=AiScope.from_record(artifact.scope),
        )
        verified = SectionVerifier(ctx).verify_all(sections)
        if has_reliable_evidence(artifact.task_version):
            return verified
        legacy = AiIssue(code="LEGACY_VERSION", message=LEGACY_MESSAGE)
        return tuple(
            s.model_copy(update={"status": SectionStatus.BLOCKED, "issues": (legacy, *s.issues)})
            for s in verified
        )
