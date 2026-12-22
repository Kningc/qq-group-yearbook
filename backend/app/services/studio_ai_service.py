"""Attaches verified AI copy to editing reports as self-contained copies (ADR-005 §7)."""

from __future__ import annotations

import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from app.domain.ai_models import AI_TASK_VERSION, AiArtifact, AiMode, AiSection, SectionStatus
from app.domain.ai_stats import build_stat_table
from app.domain.enums import SnapshotStatus
from app.domain.errors import AiContentError, FrozenPlanError, NotFoundError
from app.domain.ids import DatasetId, GroupId, PlanId
from app.domain.placeholders import STAT_PLACEHOLDER_RE
from app.domain.recap_models import AttachedAiSection, RecapAiContent, RecapPlan
from app.recap.freezer import compute_ai_artifact_version
from app.services.ai_verification import ArtifactVerifier, require_reliable
from app.services.studio_snapshot_builder import plan_matches_dataset_scope
from app.storage.repos.ai_artifacts import SqliteAiArtifactRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.recap import SqliteRecapRepository


@dataclass(frozen=True)
class AttachResult:
    plan: RecapPlan
    attached: int
    skipped: list[tuple[str, str]]  # section id, reason


def _skip_reason(section: AiSection, stat_keys: Collection[str]) -> str | None:
    if section.status == SectionStatus.UNKNOWN:
        return "证据不足，模型未作判断"
    if section.status == SectionStatus.BLOCKED:
        return "未通过核验"
    if not section.publishable:
        return "等待人工复核或已驳回"
    body = f"{section.title}\n{section.text}"
    if any(k not in stat_keys for k in STAT_PLACEHOLDER_RE.findall(body)):
        return "引用了本报告没有的统计"
    return None


def _coverage(artifact: AiArtifact) -> tuple[float | None, str]:
    c = artifact.coverage
    if c.get("statistics_only"):
        return None, "只依据本卡统计，未读取聊天原文"
    ratio = c.get("coverage_ratio")
    if ratio is None:
        return None, ""
    return float(ratio), (
        f"AI 阅读了 {int(c['read_messages']):,} / {int(c['total_messages']):,} 条有效发言"
        f"（{float(ratio) * 100:.1f}%）"
    )


class StudioAiService:
    def __init__(
        self,
        *,
        recap_repo: SqliteRecapRepository,
        dataset_repo: SqliteDatasetRepository,
        artifact_repo: SqliteAiArtifactRepository,
        verifier: ArtifactVerifier,
    ) -> None:
        self._recap = recap_repo
        self._datasets = dataset_repo
        self._artifacts = artifact_repo
        self._verifier = verifier

    def _editing_plan(self, plan_id: str) -> RecapPlan:
        plan = self._recap.get_plan(PlanId(plan_id))
        if plan is None:
            raise NotFoundError(f"Recap plan not found: {plan_id}")
        if plan.status == SnapshotStatus.FROZEN:
            raise FrozenPlanError("已冻结报告不能更换 AI 文案，请新建编辑中报告")
        return plan

    def _save(self, plan: RecapPlan, content: RecapAiContent) -> RecapPlan:
        version = plan.plan_version + 1
        pins = plan.version_pins.model_copy(
            update={
                "ai_artifact_version": compute_ai_artifact_version(plan.modules, content),
                "theme_plan_version": f"{plan.theme_id}@v{version}",
            }
        )
        return self._recap.save_plan(
            plan.model_copy(
                update={
                    "ai_content": content,
                    "version_pins": pins,
                    "plan_version": version,
                    "updated_at_ms": int(time.time() * 1000),
                }
            )
        )

    def attach(
        self, plan_id: str, artifact_id: str, section_ids: Sequence[str] | None = None
    ) -> AttachResult:
        """Copy publishable sections into the report.

        Without `section_ids`, sections that are not ready are skipped and listed. Naming one
        that is not ready is an error, so nothing is published by accident.
        """
        plan = self._editing_plan(plan_id)
        artifact = self._artifacts.get(artifact_id)
        if artifact is None or artifact.group_id != str(plan.group_id):
            raise NotFoundError(f"AI artifact not found: {artifact_id}")
        if artifact.mode == AiMode.ONDEMAND:
            raise AiContentError("按需解读只在工作台查看，不能放进报告")
        if self._artifacts.list_versions(artifact.lineage_id)[0].artifact_id != artifact_id:
            raise AiContentError("这不是最新版本，请选择最新版本")
        require_reliable(artifact)
        self._require_same_scope(plan, artifact)
        # Rules and data may have changed since this draft was last checked.
        artifact = self._artifacts.save(
            artifact.model_copy(
                update={"sections": self._verifier.verify(artifact, artifact.sections)}
            )
        )
        snapshot = (
            self._recap.get_snapshot(plan.snapshot_id) if plan.snapshot_id is not None else None
        )
        stat_keys = build_stat_table(snapshot.payload.get("metrics") or {}) if snapshot else {}

        by_id = {s.section_id: s for s in artifact.sections}
        for wanted in section_ids or ():
            if wanted not in by_id:
                raise NotFoundError(f"AI section not found: {wanted}")
            reason = _skip_reason(by_id[wanted], stat_keys)
            if reason:
                raise AiContentError(f"“{by_id[wanted].title or '短评'}”不能放进报告：{reason}")
        chosen: list[AiSection] = []
        skipped: list[tuple[str, str]] = []
        for section in artifact.sections:
            if section_ids is not None and section.section_id not in section_ids:
                continue
            reason = _skip_reason(section, stat_keys)
            if reason:
                skipped.append((section.section_id, reason))
            else:
                chosen.append(section)
        if not chosen:
            raise AiContentError("没有可以放进报告的段落，请先完成人工复核")

        ratio, note = _coverage(artifact)
        fresh = tuple(
            AttachedAiSection(
                **s.model_dump(),
                artifact_id=artifact.artifact_id,
                lineage_id=artifact.lineage_id,
                artifact_version=artifact.version,
                coverage_ratio=ratio,
                coverage_note=note,
                verified_version=AI_TASK_VERSION,
            )
            for s in chosen
        )
        replaced = {(s.slot, s.kind, s.subject_member_key) for s in fresh}
        narrative = artifact.mode == AiMode.MAPREDUCE

        def keep(old: AttachedAiSection) -> bool:
            if narrative:  # one narrative per report; adding single sections of it merges
                same = old.lineage_id == artifact.lineage_id
                if old.slot == "narrative" and not same:
                    return False
                return old.section_id not in {s.section_id for s in fresh}
            return (old.slot, old.kind, old.subject_member_key) not in replaced

        kept = tuple(s for s in plan.ai_content.sections if keep(s))
        order = {sid: i for i, sid in enumerate(by_id)}
        sections = tuple(
            sorted(
                (*kept, *fresh), key=lambda s: (s.slot != "narrative", order.get(s.section_id, -1))
            )
        )
        content = plan.ai_content.model_copy(update={"sections": sections})
        return AttachResult(self._save(plan, content), len(fresh), skipped)

    def _require_same_scope(self, plan: RecapPlan, artifact: AiArtifact) -> None:
        ds = (
            self._datasets.get_dataset(DatasetId(str(plan.dataset_id)))
            if plan.dataset_id is not None
            else None
        )
        scope = artifact.scope
        if (
            ds is None
            or artifact.dataset_id != str(ds.dataset_id)
            or not plan_matches_dataset_scope(plan, ds)
            or sorted(scope.get("import_ids", [])) != sorted(str(i) for i in ds.import_ids)
            or (scope.get("start_ts_ms"), scope.get("end_ts_ms")) != (ds.start_ts_ms, ds.end_ts_ms)
        ):
            raise AiContentError("文案与报告的数据范围不同，请同步报告后重新生成文案")
        if (scope.get("interaction_scope") or "all") != plan.privacy_options.interaction_scope:
            raise AiContentError("文案与报告的互动范围不同，请在同一范围下重新生成文案")

    def update(
        self,
        plan_id: str,
        *,
        show_interpretation: bool | None = None,
        show_awards: bool | None = None,
        show_theatre: bool | None = None,
        remove_section_ids: Collection[str] = (),
    ) -> RecapPlan:
        """Change the three display switches or take sections out of a draft."""
        plan = self._editing_plan(plan_id)
        switches = {
            "show_interpretation": show_interpretation,
            "show_awards": show_awards,
            "show_theatre": show_theatre,
        }
        content = plan.ai_content.model_copy(
            update={
                **{k: v for k, v in switches.items() if v is not None},
                "sections": tuple(
                    s for s in plan.ai_content.sections if s.section_id not in remove_section_ids
                ),
            }
        )
        return self._save(plan, content)

    def withdraw(self, group_id: str, lineage_id: str, section_id: str) -> None:
        """A rejected or rewritten section leaves every draft; frozen reports keep theirs."""
        for plan in self._recap.list_plans_for_group(GroupId(group_id)):
            if plan.status == SnapshotStatus.FROZEN:
                continue
            left = tuple(
                s
                for s in plan.ai_content.sections
                if not (s.lineage_id == lineage_id and s.section_id == section_id)
            )
            if len(left) != len(plan.ai_content.sections):
                self._save(plan, plan.ai_content.model_copy(update={"sections": left}))
