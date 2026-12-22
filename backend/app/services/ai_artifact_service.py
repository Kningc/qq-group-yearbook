"""Verification, human review, editing, and version history of generated copy."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.ai.pseudonymizer import Pseudonymizer
from app.domain.ai_models import (
    AiArtifact,
    AiMode,
    AiQuote,
    AiSection,
    ReviewDecision,
    SectionStatus,
    TheatreLine,
    has_reliable_evidence,
)
from app.domain.ai_stats import resolve_stat_placeholders
from app.domain.enums import DisplayMode
from app.domain.errors import AiContentError, NotFoundError
from app.domain.ids import MemberKey
from app.domain.placeholders import MEMBER_PLACEHOLDER_RE
from app.governance.identity import IdentityPresenter
from app.services.ai_material import AiMaterialLoader
from app.services.ai_verification import ArtifactVerifier, require_reliable
from app.storage.repos.ai_artifacts import SqliteAiArtifactRepository


@dataclass(frozen=True)
class SectionEdit:
    """User changes to one section; fields left as None keep their value."""

    section_id: str
    title: str | None = None
    text: str | None = None
    evidence_ids: tuple[str, ...] | None = None
    quotes: tuple[tuple[str, str], ...] | None = None
    lines: tuple[tuple[str, str], ...] | None = None


@dataclass(frozen=True)
class PresentedArtifact:
    """Artifact plus workbench-readable text; the stored placeholders stay untouched."""

    artifact: AiArtifact
    display: dict[str, dict[str, Any]]
    in_scope: bool
    captions_stale: bool
    is_latest: bool
    needs_regeneration: bool


def _now_ms() -> int:
    return int(time.time() * 1000)


class AiArtifactService:
    def __init__(
        self,
        *,
        repo: SqliteAiArtifactRepository,
        material: AiMaterialLoader,
        verifier: ArtifactVerifier,
        on_withdrawn: Callable[[str, str, str], None],
    ) -> None:
        """`on_withdrawn(group_id, lineage_id, section_id)` removes a section from drafts."""
        self._repo = repo
        self._material = material
        self._verifier = verifier
        self._on_withdrawn = on_withdrawn

    # ---- reading -------------------------------------------------------------------------

    def get(self, artifact_id: str) -> AiArtifact:
        artifact = self._repo.get(artifact_id)
        if artifact is None:
            raise NotFoundError(f"AI artifact not found: {artifact_id}")
        return artifact

    def latest(self, lineage_id: str) -> AiArtifact:
        versions = self._repo.list_versions(lineage_id)
        if not versions:
            raise NotFoundError(f"AI artifact not found: {lineage_id}")
        return versions[0]

    def latest_section(self, artifact_id: str, section_id: str) -> tuple[AiArtifact, AiSection]:
        artifact = self.latest(self.get(artifact_id).lineage_id)
        section = next((s for s in artifact.sections if s.section_id == section_id), None)
        if section is None:
            raise NotFoundError(f"AI section not found: {section_id}")
        require_reliable(artifact)  # a rewrite would send messages from the unreliable list
        return artifact, section

    def show_label(self, dataset_id: str, label: str) -> str:
        """Labels may name members through placeholders; the workbench shows current names."""
        if "{{" not in label:
            return label
        presenter = IdentityPresenter(self._material.members(dataset_id))
        return MEMBER_PLACEHOLDER_RE.sub(
            lambda m: str(presenter.resolve(MemberKey(m.group(1)), DisplayMode.WORKBENCH)), label
        )

    def list_latest(self, dataset_id: str) -> list[PresentedArtifact]:
        self._material.dataset_and_group(dataset_id)
        return [self.present(a) for a in self._repo.list_latest(dataset_id)]

    def list_versions(self, artifact_id: str) -> list[AiArtifact]:
        return self._repo.list_versions(self.get(artifact_id).lineage_id)

    def present(self, artifact: AiArtifact) -> PresentedArtifact:
        ds, group = self._material.dataset_and_group(artifact.dataset_id)
        presenter = IdentityPresenter(self._material.members(artifact.dataset_id))
        values = {k: v["text"] for k, v in artifact.stats.items()}

        def show(text: str) -> str:
            named = MEMBER_PLACEHOLDER_RE.sub(
                lambda m: str(presenter.resolve(MemberKey(m.group(1)), DisplayMode.WORKBENCH)),
                text,
            )
            return resolve_stat_placeholders(named, values)[0]

        display = {
            s.section_id: {
                "title": show(s.title),
                "text": show(s.text),
                "quotes": [
                    {
                        "sender": show(f"{{{{member:{q.member_key}}}}}") if q.member_key else "",
                        "text": show(q.text),
                    }
                    for q in s.quotes
                ],
                "lines": [{"speaker": show(x.speaker), "text": show(x.text)} for x in s.lines],
                "subject": (
                    show(f"{{{{member:{s.subject_member_key}}}}}") if s.subject_member_key else None
                ),
            }
            for s in artifact.sections
        }
        scope = artifact.scope
        return PresentedArtifact(
            artifact=artifact,
            display=display,
            in_scope=(
                sorted(scope.get("import_ids", [])) == sorted(str(i) for i in ds.import_ids)
                and scope.get("start_ts_ms") == ds.start_ts_ms
                and scope.get("end_ts_ms") == ds.end_ts_ms
            ),
            captions_stale=(
                artifact.vlm_cache_version is not None
                and artifact.vlm_cache_version != self._material.vlm_version(str(group.group_id))
            ),
            is_latest=self.latest(artifact.lineage_id).artifact_id == artifact.artifact_id,
            needs_regeneration=not has_reliable_evidence(artifact.task_version),
        )

    # ---- creating versions ---------------------------------------------------------------

    def create(
        self,
        *,
        group_id: str,
        dataset_id: str,
        job_id: str,
        mode: AiMode,
        label: str,
        scope: Mapping[str, Any],
        sections: Sequence[AiSection],
        coverage: Mapping[str, Any],
        stats: Mapping[str, dict[str, str]],
        authorized_msg_ids: Sequence[str],
        vlm_cache_version: int | None,
    ) -> AiArtifact:
        """Verify freshly generated sections and store them as version 1."""
        artifact_id = f"aia_{uuid.uuid4().hex[:12]}"
        draft = AiArtifact(
            artifact_id=artifact_id,
            lineage_id=artifact_id,
            version=1,
            group_id=group_id,
            dataset_id=dataset_id,
            job_id=job_id,
            mode=mode,
            label=label,
            scope=dict(scope),
            coverage=dict(coverage),
            stats=dict(stats),
            authorized_msg_ids=tuple(authorized_msg_ids),
            vlm_cache_version=vlm_cache_version,
            created_at_ms=_now_ms(),
        )
        return self._repo.save(
            draft.model_copy(update={"sections": self._verifier.verify(draft, sections)})
        )

    def _next_version(
        self, base: AiArtifact, sections: tuple[AiSection, ...], *, origin: str, job_id: str | None
    ) -> AiArtifact:
        return self._repo.save(
            base.model_copy(
                update={
                    "artifact_id": f"aia_{uuid.uuid4().hex[:12]}",
                    "version": self.latest(base.lineage_id).version + 1,
                    "sections": sections,
                    "origin": origin,
                    "job_id": job_id or base.job_id,
                    "created_at_ms": _now_ms(),
                }
            )
        )

    def replace_section(self, lineage_id: str, fresh: AiSection, *, job_id: str) -> AiArtifact:
        """Store a regenerated section as a new version; every other section is kept as is."""
        base = self.latest(lineage_id)
        verified = self._verifier.verify(base, [fresh])[0]
        sections = tuple(verified if s.section_id == fresh.section_id else s for s in base.sections)
        self._on_withdrawn(base.group_id, lineage_id, fresh.section_id)
        return self._next_version(base, sections, origin="regenerated", job_id=job_id)

    def edit_and_verify(self, artifact_id: str, edits: Sequence[SectionEdit]) -> AiArtifact:
        """Apply user edits and run every gate again; without edits, re-check the whole draft."""
        base = self.get(artifact_id)
        if self.latest(base.lineage_id).artifact_id != artifact_id:
            raise AiContentError("这不是最新版本，请先切换到最新版本再编辑")
        if edits:
            require_reliable(base)
        by_id = {e.section_id: e for e in edits}
        unknown = by_id.keys() - {s.section_id for s in base.sections}
        if unknown:
            raise NotFoundError(f"AI section not found: {sorted(unknown)[0]}")
        pseudo = Pseudonymizer(self._material.members(base.dataset_id))
        changed: set[str] = set()
        drafts: list[AiSection] = []
        for s in base.sections:
            edited = self._apply(s, by_id[s.section_id], pseudo) if s.section_id in by_id else s
            if edited != s:
                changed.add(s.section_id)
                edited = edited.model_copy(
                    update={"edited": True, "review": ReviewDecision.PENDING}
                )
            drafts.append(edited)
        verified = self._verifier.verify(base, drafts)
        for before, after in zip(base.sections, verified, strict=True):
            if after.section_id in changed or (before.publishable and not after.publishable):
                self._on_withdrawn(base.group_id, base.lineage_id, after.section_id)
        if not changed:
            return self._repo.save(base.model_copy(update={"sections": verified}))
        return self._next_version(base, verified, origin="edited", job_id=None)

    @staticmethod
    def _apply(section: AiSection, edit: SectionEdit, pseudo: Pseudonymizer) -> AiSection:
        """Member names typed by hand become placeholders, so hiding keeps working on them."""
        update: dict[str, Any] = {}
        if edit.title is not None:
            update["title"] = pseudo.bind_names(edit.title.strip())
        if edit.text is not None:
            update["text"] = pseudo.bind_names(edit.text.strip())
        if edit.evidence_ids is not None:
            update["evidence_ids"] = tuple(
                dict.fromkeys(i.strip() for i in edit.evidence_ids if i.strip())
            )
        if edit.quotes is not None:
            update["quotes"] = tuple(
                AiQuote(msg_id=mid.strip(), text=pseudo.bind_names(text.strip()))
                for mid, text in edit.quotes
                if text.strip()
            )
        if edit.lines is not None:
            update["lines"] = tuple(
                TheatreLine(
                    speaker=pseudo.bind_names(speaker.strip()), text=pseudo.bind_names(text.strip())
                )
                for speaker, text in edit.lines
                if text.strip()
            )
        old_quotes = tuple((q.msg_id, q.text) for q in section.quotes)
        if tuple((q.msg_id, q.text) for q in update.get("quotes", section.quotes)) == old_quotes:
            update.pop("quotes", None)
        return section.model_copy(update=update)

    # ---- human review --------------------------------------------------------------------

    def review(self, artifact_id: str, section_id: str, decision: ReviewDecision) -> AiArtifact:
        """Record a decision. A blocked section cannot be approved, only edited."""
        base = self.get(artifact_id)
        if self.latest(base.lineage_id).artifact_id != artifact_id:
            raise AiContentError("这不是最新版本，请先切换到最新版本再复核")
        if decision == ReviewDecision.APPROVED:
            require_reliable(base)
        target = next((s for s in base.sections if s.section_id == section_id), None)
        if target is None:
            raise NotFoundError(f"AI section not found: {section_id}")
        if decision == ReviewDecision.APPROVED and target.status != SectionStatus.PASSED:
            raise AiContentError("这一段没有通过核验，不能直接批准，请先编辑或重新生成")
        updated = target.model_copy(update={"review": decision})
        if not updated.publishable:
            self._on_withdrawn(base.group_id, base.lineage_id, section_id)
        return self._repo.save(
            base.model_copy(
                update={
                    "sections": tuple(
                        updated if s.section_id == section_id else s for s in base.sections
                    )
                }
            )
        )

    def delete(self, artifact_id: str) -> int:
        """Delete every version of a draft. Reports keep the copies attached to them."""
        return self._repo.delete_lineage(self.get(artifact_id).lineage_id)
