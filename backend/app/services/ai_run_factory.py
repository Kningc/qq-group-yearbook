"""Turns prepared requests into a persisted run with hashed previews. Sends nothing."""

from __future__ import annotations

import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.ai.preview_binder import HashPreviewBinder, grant_binding
from app.ai.tokens import estimate_request_tokens
from app.domain.ai_models import (
    AiBatch,
    AiMode,
    AiRequest,
    AiRun,
    AiSlot,
    AiSlotConfig,
    ConfirmMode,
)
from app.domain.ai_stats import StatValue
from app.domain.errors import AiBudgetError, AiContentError
from app.governance.contact_scrub import EMAIL_RE, PHONE_RE, normalize_width
from app.governance.invisible import clean_unicode
from app.jobs.runner import JobRunner
from app.services.ai_config_service import AiConfigService
from app.services.ai_material import AiMaterialLoader, AiScope
from app.storage.repos.ai_runs import SqliteAiRunRepository


@dataclass(frozen=True)
class PreviewSpec:
    mode: AiMode
    options: dict[str, Any] = field(default_factory=dict)
    scope: AiScope = field(default_factory=AiScope)
    confirm_mode: ConfirmMode | None = None
    max_budget_tokens: int | None = None


@dataclass(frozen=True)
class Draft:
    """One request before it gets a batch id and its hashes."""

    label: str
    request: AiRequest
    config: AiSlotConfig
    coverage: dict[str, Any] = field(default_factory=dict)
    images: int = 0
    evidence: dict[str, str] = field(default_factory=dict)


def _require_clean(request: AiRequest) -> None:
    """Last gate for every request of every mode. Text that skipped the cleaning is refused.

    It repeats only checks that ordinary text and the request templates can never fail.
    """
    for message in request.body.get("messages", []):
        content = message.get("content")
        parts = [content] if isinstance(content, str) else [p.get("text") or "" for p in content]
        for text in parts:
            norm = normalize_width(text)
            if clean_unicode(text) != text or EMAIL_RE.search(norm) or PHONE_RE.search(norm):
                raise AiContentError("脱敏检查未通过，已停止生成请求")


def _now_ms() -> int:
    return int(time.time() * 1000)


def stat_rows(stats: Sequence[StatValue]) -> dict[str, dict[str, str]]:
    return {s.key: {"label": s.label, "text": s.text} for s in stats}


class AiRunFactory:
    def __init__(
        self,
        *,
        config: AiConfigService,
        binder: HashPreviewBinder,
        run_repo: SqliteAiRunRepository,
        job_runner: JobRunner,
        material: AiMaterialLoader,
    ) -> None:
        self._config = config
        self._binder = binder
        self._runs = run_repo
        self._jobs = job_runner
        self._material = material

    def budget(self, requested: int | None) -> int:
        """The user can lower the budget of one task, never raise it above the setting."""
        cap = self._config.require_enabled().max_budget_tokens
        return min(requested or cap, cap)

    def create_run(
        self,
        *,
        dataset_id: str,
        mode: AiMode,
        label: str,
        drafts: Sequence[Draft],
        budget: int,
        confirm_mode: ConfirmMode,
        scope: AiScope,
        options: Mapping[str, Any],
        context: Mapping[str, Any],
        fingerprint: str,
        reserve: int = 0,
    ) -> AiRun:
        """Persist the run and its previews. Nothing is sent here.

        `reserve` is the part of the budget kept for a later phase.
        """
        ds, _group = self._material.dataset_and_group(dataset_id)
        total = sum(
            estimate_request_tokens(d.request.body, d.images) + d.config.max_output_tokens
            for d in drafts
        )
        if total + reserve > budget:
            raise AiBudgetError(
                f"预计需要 {total + reserve:,} token，超过预算 {budget:,}。请调高预算或缩小范围",
                details={"estimated_tokens": total + reserve, "max_budget_tokens": budget},
            )
        job = self._jobs.create(
            f"ai_{mode.value}",
            target_id=dataset_id,
            checkpoint={"mode": mode.value, "label": label},
        )
        batches = [
            self.make_batch(str(job.job_id), d, seq=i, budget=budget)
            for i, d in enumerate(drafts, start=1)
        ]
        preauth = confirm_mode == ConfirmMode.PREAUTHORIZED and mode == AiMode.MAPREDUCE
        endpoints = self.grant_endpoints() if preauth else {}
        run = AiRun(
            job_id=str(job.job_id),
            group_id=str(ds.group_id),
            dataset_id=dataset_id,
            mode=mode,
            label=label,
            confirm_mode=ConfirmMode.PREAUTHORIZED if preauth else ConfirmMode.STRICT,
            options=dict(options),
            scope=self._material.scope_record(dataset_id, scope),
            source_fingerprint=fingerprint,
            max_budget=budget,
            preauth_hash=(
                self._binder.compute_hash(
                    grant_binding(
                        [b.preview_hash for b in batches],
                        endpoints,
                        fingerprint,
                        budget,
                    )
                )
                if preauth
                else None
            ),
            grant_endpoints=endpoints,
            context=dict(context),
            created_at_ms=_now_ms(),
        )
        self._runs.save_run(run)
        self._runs.add_batches(batches, confirm_mode=run.confirm_mode.value)
        return run

    def make_batch(self, job_id: str, draft: Draft, *, seq: int, budget: int) -> AiBatch:
        _require_clean(draft.request)
        text_hash, image_hash = self._binder.preview_hashes(draft.request, budget)
        return AiBatch(
            batch_id=f"aib_{uuid.uuid4().hex[:12]}",
            job_id=job_id,
            phase=draft.request.phase,
            seq=seq,
            label=draft.label,
            request=draft.request.model_copy(update={"evidence": draft.evidence}),
            preview_hash=text_hash,
            image_hash=image_hash,
            est_input_tokens=estimate_request_tokens(draft.request.body, draft.images),
            max_output_tokens=draft.config.max_output_tokens,
            coverage=draft.coverage,
        )

    def grant_endpoints(self) -> dict[str, tuple[str, str]]:
        """Service address and model of every phase a pre-authorized run may use."""
        out: dict[str, tuple[str, str]] = {}
        for slot in (AiSlot.MAP, AiSlot.REDUCE):
            config = self._config.require_slot(slot)
            out[slot.value] = (config.base_url, config.model)
        return out
