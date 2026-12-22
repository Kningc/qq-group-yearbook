"""Confirms, sends, retries, and finishes AI runs on top of the shared job state machine."""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress

from app.ai.gateway import OpenAiGateway
from app.ai.modes import mapreduce
from app.ai.preview_binder import DispatchTicket, HashPreviewBinder, RunGrant, grant_binding
from app.domain.ai_models import (
    AiBatch,
    AiBatchStatus,
    AiMode,
    AiRun,
    AiSlot,
    ConfirmMode,
)
from app.domain.enums import ComputeStatus
from app.domain.errors import (
    AiContentError,
    AiDispatchError,
    DomainError,
    NotFoundError,
    UnverifiedAiDispatchError,
)
from app.domain.ids import JobId
from app.jobs.runner import JobRunner
from app.services.ai_answer_reader import AiAnswerReader
from app.services.ai_artifact_service import AiArtifactService
from app.services.ai_config_service import AiConfigService
from app.services.ai_material import AiMaterialLoader
from app.services.ai_run_factory import AiRunFactory, Draft
from app.services.ai_run_models import (
    AiRunView,
    BatchConfirmation,
    map_coverage,
    merged_evidence,
    rebind_request,
)
from app.services.vlm_service import VlmService
from app.storage.repos.ai_runs import SqliteAiRunRepository

# The provider may have done the work even though no usable answer arrived, so count it.
_BILLED_FAILURES = frozenset(
    {"TIMEOUT", "OUTPUT_TRUNCATED", "INVALID_RESPONSE", "RESPONSE_TOO_LARGE"}
)
_SENDABLE = frozenset({AiBatchStatus.AWAITING, AiBatchStatus.FAILED, AiBatchStatus.SKIPPED_BUDGET})


class AiRunService:
    def __init__(
        self,
        *,
        config: AiConfigService,
        binder: HashPreviewBinder,
        gateway: OpenAiGateway,
        factory: AiRunFactory,
        run_repo: SqliteAiRunRepository,
        job_runner: JobRunner,
        material: AiMaterialLoader,
        artifacts: AiArtifactService,
        vlm: VlmService,
    ) -> None:
        self._config = config
        self._binder = binder
        self._gateway = gateway
        self._factory = factory
        self._runs = run_repo
        self._jobs = job_runner
        self._material = material
        self._artifacts = artifacts
        self._vlm = vlm
        self._reader = AiAnswerReader(material=material, vlm=vlm)

    # ---- views ---------------------------------------------------------------------------

    def view(self, job_id: str) -> AiRunView:
        run = self._runs.get_run(job_id)
        if run is None:
            raise NotFoundError(f"AI job not found: {job_id}")
        return AiRunView(run, self._jobs.get(JobId(job_id)), self._runs.list_batches(job_id))

    def batch_detail(self, job_id: str, batch_id: str) -> tuple[AiRunView, AiBatch]:
        view = self.view(job_id)
        batch = next((b for b in view.batches if b.batch_id == batch_id), None)
        if batch is None:
            raise NotFoundError(f"AI batch not found: {batch_id}")
        return view, batch

    def require_group(self, job_id: str, group_id: str) -> None:
        if self.view(job_id).run.group_id != group_id:
            raise NotFoundError(f"AI job {job_id} does not belong to group {group_id}")

    def list_views(self, dataset_id: str) -> list[AiRunView]:
        self._material.dataset_and_group(dataset_id)
        return [self.view(r.job_id) for r in self._runs.list_runs(dataset_id)]

    # ---- confirmation --------------------------------------------------------------------

    def _budget(self, run: AiRun) -> int:
        """Lowering the global budget also invalidates confirmations given under a higher one."""
        return min(run.max_budget, self._config.require_enabled().max_budget_tokens)

    def _require_fresh(self, run: AiRun) -> None:
        current = self._material.fingerprint(
            run.dataset_id, use_captions=bool(run.scope.get("use_captions"))
        )
        if current != run.source_fingerprint:
            raise UnverifiedAiDispatchError(
                "数据、词库、机器人名单或成员隐私设置在预览后有变化，请重新预览"
            )

    def _ticket(
        self, run: AiRun, batch: AiBatch, preview_hash: str | None, image_hash: str | None
    ) -> DispatchTicket:
        config = self._config.require_slot(batch.request.slot)
        return self._binder.ticket(
            rebind_request(batch.request, config),
            self._budget(run),
            confirmed_hash=preview_hash,
            confirmed_image_hash=image_hash,
        )

    def confirm(
        self,
        job_id: str,
        confirmations: Sequence[BatchConfirmation],
        *,
        preauth_hash: str | None = None,
        dataset_id: str | None = None,
    ) -> tuple[AiRunView, list[str]]:
        """Check every hash first, then claim the confirmed batches. Sends nothing itself."""
        view = self.view(job_id)
        run = view.run
        if dataset_id is not None and run.dataset_id != dataset_id:
            raise NotFoundError(f"AI job {job_id} does not belong to dataset {dataset_id}")
        self._config.require_enabled()
        self._require_fresh(run)
        by_id = {b.batch_id: b for b in view.current}
        if run.confirm_mode == ConfirmMode.PREAUTHORIZED:
            self._confirm_grant(view, preauth_hash)
            ids = [b.batch_id for b in view.current if b.status in _SENDABLE]
        else:
            if not confirmations:
                raise UnverifiedAiDispatchError("没有确认任何预览，拒绝发送")
            for c in confirmations:
                batch = by_id.get(c.batch_id)
                if batch is None:
                    raise NotFoundError(f"AI batch not found: {c.batch_id}")
                self._ticket(run, batch, c.preview_hash, c.image_hash)
            ids = [c.batch_id for c in confirmations if by_id[c.batch_id].status in _SENDABLE]
        return self._start(job_id, ids)

    def _verify_grant(self, view: AiRunView, preauth_hash: str | None) -> None:
        """The grant holds only while every endpoint, model, and the budget are as confirmed."""
        run = view.run
        # What the user was shown is the stored list, so it must be the one being used.
        if self._factory.grant_endpoints() != run.grant_endpoints:
            raise UnverifiedAiDispatchError("服务地址或模型与授权时不同，已停止发送")
        first = [b.preview_hash for b in view.batches if b.phase == "map"]
        self._binder.verify(
            grant_binding(
                first, self._factory.grant_endpoints(), run.source_fingerprint, self._budget(run)
            ),
            preauth_hash,
        )

    def _confirm_grant(self, view: AiRunView, preauth_hash: str | None) -> None:
        if preauth_hash != view.run.preauth_hash:
            raise UnverifiedAiDispatchError("授权与预览不一致，拒绝发送")
        self._verify_grant(view, preauth_hash)
        for batch in view.batches:
            if batch.phase == "map":
                self._ticket(view.run, batch, batch.preview_hash, None)
        self._runs.save_run(view.run.model_copy(update={"preauth_confirmed": True}))

    def _require_grant(self, view: AiRunView) -> None:
        """Check the earlier grant again before any step it is used for."""
        if view.run.confirm_mode != ConfirmMode.PREAUTHORIZED:
            return
        if not view.run.preauth_confirmed:
            raise UnverifiedAiDispatchError("预授权尚未确认，拒绝发送")
        self._verify_grant(view, view.run.preauth_hash)

    def retry(
        self, job_id: str, batch_ids: Collection[str] | None = None
    ) -> tuple[AiRunView, list[str]]:
        """Send failed batches again under their existing confirmation; finished ones stay."""
        view = self.view(job_id)
        self._config.require_enabled()
        self._require_fresh(view.run)
        self._require_grant(view)
        failed = [
            b
            for b in view.current
            if b.confirmed
            and b.status in {AiBatchStatus.FAILED, AiBatchStatus.SKIPPED_BUDGET}
            and (batch_ids is None or b.batch_id in batch_ids)
        ]
        if not failed and self._phase_done(view):
            return self._start(job_id, [])  # only the last local step was interrupted
        if not failed:
            raise DomainError("没有可以重试的批次")
        for b in failed:
            self._ticket(view.run, b, b.preview_hash, b.image_hash)
        return self._start(job_id, [b.batch_id for b in failed])

    @staticmethod
    def _phase_done(view: AiRunView) -> bool:
        return bool(view.current) and all(b.status == AiBatchStatus.SUCCEEDED for b in view.current)

    def continue_partial(self, job_id: str) -> tuple[AiRunView, list[str]]:
        """Go on with the batches that worked; coverage is reduced to what was really read."""
        view = self.view(job_id)
        self._config.require_enabled()
        self._require_fresh(view.run)
        self._require_grant(view)
        if not any(b.status == AiBatchStatus.SUCCEEDED for b in view.current):
            raise DomainError("还没有成功的批次，不能继续")
        options = {**view.run.options, "allow_partial": True}
        self._runs.save_run(view.run.model_copy(update={"options": options}))
        return self._start(job_id, [])

    def _start(self, job_id: str, batch_ids: Sequence[str]) -> tuple[AiRunView, list[str]]:
        job = self._jobs.get(JobId(job_id))
        if job.status in {ComputeStatus.SUCCEEDED, ComputeStatus.CANCELLED}:
            raise DomainError("这个任务已经结束，请重新生成预览")
        if job.status == ComputeStatus.RUNNING:
            raise DomainError("这个任务正在执行")
        claimed = self._runs.claim(batch_ids) if batch_ids else set()
        if batch_ids and not claimed:
            raise DomainError("这些批次已经在执行或已完成")
        self._runs.mark_confirmed(claimed)
        if job.status == ComputeStatus.FAILED:
            self._jobs.retry(JobId(job_id))
        self._jobs.start(JobId(job_id))
        return self.view(job_id), [b for b in batch_ids if b in claimed]

    # ---- execution -----------------------------------------------------------------------

    def execute(self, job_id: str, batch_ids: Sequence[str]) -> None:
        """Background entry point: send claimed batches, then move the run forward."""
        try:
            self._send(job_id, batch_ids)
            self._advance(job_id)
        except NotFoundError:
            with suppress(NotFoundError):  # the group was deleted while the job was running
                self._fail(job_id, "SOURCE_REMOVED")
        except Exception as exc:
            for b in self._runs.list_batches(job_id):
                if b.status == AiBatchStatus.RUNNING:
                    self._runs.finish_batch(
                        b.batch_id, AiBatchStatus.FAILED, error_code="INTERNAL_ERROR"
                    )
            self._fail(job_id, exc.code if isinstance(exc, DomainError) else type(exc).__name__)

    def _cancelled(self, job_id: str) -> bool:
        return self._jobs.get(JobId(job_id)).status == ComputeStatus.CANCELLED

    def _fail(self, job_id: str, reason: str) -> None:
        if self._jobs.get(JobId(job_id)).status == ComputeStatus.RUNNING:
            self._jobs.fail(JobId(job_id), reason)

    def _send(
        self,
        job_id: str,
        batch_ids: Sequence[str],
        tickets: Mapping[str, DispatchTicket] | None = None,
    ) -> None:
        if batch_ids:
            asyncio.run(self._send_all(job_id, batch_ids, tickets or {}))

    async def _send_all(
        self, job_id: str, batch_ids: Sequence[str], tickets: Mapping[str, DispatchTicket]
    ) -> None:
        view = self.view(job_id)
        run = view.run
        batches = [b for b in view.batches if b.batch_id in set(batch_ids)]
        budget = self._budget(run)
        committed = run.spent_tokens
        # Later phases of the same run must still fit after this one.
        reserve = self._reserved_for_reduce(run, batches)
        limit = min((self._config.get_slot(b.request.slot).concurrency for b in batches), default=1)
        gate = asyncio.Semaphore(max(1, limit))

        async def _one(batch: AiBatch) -> None:
            nonlocal committed
            async with gate:
                if self._cancelled(job_id):
                    self._runs.finish_batch(
                        batch.batch_id, AiBatchStatus.FAILED, error_code="CANCELLED"
                    )
                    return
                need = batch.est_input_tokens + batch.max_output_tokens
                if committed + need + reserve > budget:
                    self._runs.finish_batch(
                        batch.batch_id, AiBatchStatus.SKIPPED_BUDGET, error_code="BUDGET"
                    )
                    return
                committed += need
                used = await self._send_one(run, batch, tickets.get(batch.batch_id))
                committed += used - need

        await asyncio.gather(*(_one(b) for b in batches))

    def _reserved_for_reduce(self, run: AiRun, batches: Sequence[AiBatch]) -> int:
        if run.mode != AiMode.MAPREDUCE or not any(b.phase == "map" for b in batches):
            return 0
        config = self._config.get_slot(AiSlot.REDUCE)
        return config.max_input_tokens + config.max_output_tokens

    async def _send_one(self, run: AiRun, batch: AiBatch, ticket: DispatchTicket | None) -> int:
        """Send one batch and store its outcome. Returns the tokens it consumed."""
        need = batch.est_input_tokens + batch.max_output_tokens
        used = 0
        try:
            config = self._config.require_slot(batch.request.slot)
            request = rebind_request(batch.request, config)
            assets = self._vlm.load_assets(run, batch) if request.asset_hashes else None
            # A queued batch may have waited for minutes: check again right before sending.
            self._require_fresh(run)
            self._require_grant(self.view(run.job_id))
            proof = ticket or self._ticket(run, batch, batch.preview_hash, batch.image_hash)
            answer = await self._gateway.complete(
                request, proof, timeout_s=config.timeout_s, assets=assets
            )
            used = answer.input_tokens + answer.output_tokens
            result = self._reader.accept(run, batch, answer.text)
        except DomainError as exc:
            category = str(exc.details.get("category") or exc.code)
            if isinstance(exc, AiDispatchError) and not used and category in _BILLED_FAILURES:
                used = need
            self._runs.finish_batch(
                batch.batch_id, AiBatchStatus.FAILED, error_code=category, used_tokens=used
            )
        else:
            self._runs.finish_batch(
                batch.batch_id, AiBatchStatus.SUCCEEDED, result=result, used_tokens=used
            )
        if used:
            self._runs.add_spent(run.job_id, used)
        return used

    # ---- moving forward ------------------------------------------------------------------

    def _advance(self, job_id: str) -> None:
        """Decide the next step after a set of batches finished."""
        if self._cancelled(job_id):
            return
        view = self.view(job_id)
        run = view.run
        current = view.current
        if any(b.status == AiBatchStatus.RUNNING for b in current):
            return  # another worker still holds batches and will move the run forward
        done = [b for b in current if b.status == AiBatchStatus.SUCCEEDED]
        bad = [
            b for b in current if b.status in {AiBatchStatus.FAILED, AiBatchStatus.SKIPPED_BUDGET}
        ]
        partial = bool(run.options.get("allow_partial")) and bool(done)
        progress = len(done) / max(1, len(current))
        if bad and not partial:
            self._jobs.report_progress(JobId(job_id), progress * 0.9)
            self._fail(job_id, f"{len(bad)}/{len(current)} 批未完成，可单独重试")
            return
        if any(b.status == AiBatchStatus.AWAITING for b in current) and not partial:
            self._jobs.report_progress(JobId(job_id), progress * 0.9)
            self._jobs.pause(JobId(job_id))
            return
        if run.mode == AiMode.MAPREDUCE and current[0].phase == "map":
            self._open_reduce(view, done)
            return
        if run.mode != AiMode.VLM:
            run = self._finish(run, done)
        self._jobs.succeed(JobId(job_id), checkpoint={"artifact_id": run.artifact_id})

    def _open_reduce(self, view: AiRunView, done: Sequence[AiBatch]) -> None:
        """Build the real merge request from the map answers and ask for it, or send it."""
        run = view.run
        # Settings and data may have changed while the map phase was running.
        self._require_grant(view)
        self._require_fresh(run)
        maps = [b for b in view.batches if b.phase == "map"]
        config = self._config.require_slot(AiSlot.REDUCE)
        request, dropped = mapreduce.build_reduce_request(
            config,
            map_results=[(b.label, b.result or {}) for b in done],
            stats=run.context.get("stats", {}),
            eligible_codes=run.context.get("eligible", []),
            options=run.options,
            pseudo=self._reader.pseudo(run),
            fingerprint=run.source_fingerprint,
        )
        coverage = map_coverage(run, done, len(maps))
        coverage["dropped_map_items"] = dropped
        budget = self._budget(run)
        batch = self._factory.make_batch(
            run.job_id,
            Draft("汇总", request, config, coverage, evidence=merged_evidence(done)),
            seq=1,
            budget=budget,
        )
        if run.confirm_mode == ConfirmMode.STRICT:
            self._runs.add_batches([batch], confirm_mode=run.confirm_mode.value)
            self._jobs.report_progress(JobId(run.job_id), 0.6)
            self._jobs.pause(JobId(run.job_id))
            return
        ticket = self._binder.ticket_from_grant(
            request,
            RunGrant(run.grant_endpoints, run.source_fingerprint, run.max_budget),
            committed_tokens=run.spent_tokens,
            request_tokens=batch.est_input_tokens + batch.max_output_tokens,
        )
        self._runs.add_batches([batch], confirm_mode=run.confirm_mode.value)
        claimed = self._runs.claim([batch.batch_id])
        self._runs.mark_confirmed(claimed)
        self._send(run.job_id, list(claimed), {batch.batch_id: ticket})
        self._advance(run.job_id)

    def _finish(self, run: AiRun, done: Sequence[AiBatch]) -> AiRun:
        sections = [
            s
            for b in done
            for s in self._reader.sections(run, b, str((b.result or {}).get("raw", "")))
        ]
        if not sections:
            raise AiContentError("模型没有给出任何段落")
        if run.mode == AiMode.REGENERATE:
            artifact = self._artifacts.replace_section(
                str(run.options["lineage_id"]), sections[0], job_id=run.job_id
            )
        else:
            coverage = dict(run.context.get("coverage", {}))
            for b in done:
                if b.phase == "reduce":
                    coverage = dict(b.coverage)
            artifact = self._artifacts.create(
                group_id=run.group_id,
                dataset_id=run.dataset_id,
                job_id=run.job_id,
                mode=run.mode,
                label=run.label,
                scope={**run.scope, "options": run.options},
                sections=sections,
                coverage=coverage,
                stats=run.context.get("stats", {}),
                authorized_msg_ids=list(merged_evidence(done).values()),
                vlm_cache_version=(
                    self._material.vlm_version(run.group_id)
                    if run.scope.get("use_captions")
                    else None
                ),
            )
        return self._runs.save_run(run.model_copy(update={"artifact_id": artifact.artifact_id}))
