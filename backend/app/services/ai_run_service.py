"""Sends AI requests under the user's grant and hands the answers over, one by one."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from app.ai.answers import UnusableAnswerError
from app.ai.gateway import OpenAiGateway
from app.ai.last_look import with_all_risks
from app.ai.preview_binder import HashPreviewBinder, hashes
from app.ai.prompts import follow_up, with_settings
from app.ai.tokens import estimate_request_tokens
from app.domain.ai_models import (
    AiBatch,
    AiBatchStatus,
    AiGrant,
    AiKind,
    AiRequest,
    AiRun,
    AiSlot,
    AiSlotConfig,
)
from app.domain.entities import JobRecord
from app.domain.enums import ComputeStatus
from app.domain.errors import (
    AiDispatchError,
    DomainError,
    NotFoundError,
    UnverifiedAiDispatchError,
)
from app.domain.ids import JobId
from app.jobs.runner import JobRunner
from app.services.ai_config_service import AiConfigService
from app.services.ai_grant_service import AiGrantService
from app.services.ai_material import AiMaterialLoader
from app.services.ai_note_service import AiNoteService
from app.services.ai_requests import AiRequestBuilder
from app.services.vlm_service import VlmService
from app.storage.repos.ai_runs import AiUsage, SqliteAiRunRepository

# The provider may have done the work even though no usable answer arrived, so count it.
_BILLED_FAILURES = frozenset(
    {
        "TIMEOUT",
        "OUTPUT_TRUNCATED",
        "THINKING_USED_OUTPUT",
        "INVALID_RESPONSE",
        "RESPONSE_TOO_LARGE",
    }
)
#: Worth another try without asking: the same request often works a moment later.
_PASSING = frozenset({"INVALID_MODEL_OUTPUT", "INVALID_RESPONSE", "HTTP_429", "HTTP_503"})
_OPEN = frozenset({AiBatchStatus.FAILED, AiBatchStatus.SKIPPED_BUDGET})


@dataclass(frozen=True)
class AiRunView:
    run: AiRun
    job: JobRecord
    batches: list[AiBatch]

    @property
    def waiting(self) -> list[AiBatch]:
        """Requests that hold something masking left behind and need the user's word."""
        if self.job.status == ComputeStatus.CANCELLED:
            return []
        return [b for b in self.batches if b.status == AiBatchStatus.AWAITING]


class _Purse:
    """Budget of one run. Spent tokens plus the worst case of all under way never exceed it."""

    def __init__(self, left: int) -> None:
        self._left = left

    def reserve(self, tokens: int) -> bool:
        if tokens > self._left:
            return False
        self._left -= tokens
        return True

    def settle(self, reserved: int, used: int) -> None:
        self._left += reserved - used


def slot_of(kind: AiKind) -> AiSlot:
    return AiSlot.VISION if kind == AiKind.IMAGE else AiSlot.TEXT


class AiRunService:
    def __init__(
        self,
        *,
        config: AiConfigService,
        grants: AiGrantService,
        binder: HashPreviewBinder,
        gateway: OpenAiGateway,
        builder: AiRequestBuilder,
        run_repo: SqliteAiRunRepository,
        job_runner: JobRunner,
        material: AiMaterialLoader,
        notes: AiNoteService,
        vlm: VlmService,
    ) -> None:
        self._config = config
        self._grants = grants
        self._binder = binder
        self._gateway = gateway
        self._builder = builder
        self._runs = run_repo
        self._jobs = job_runner
        self._material = material
        self._notes = notes
        self._vlm = vlm

    # ---- views ---------------------------------------------------------------------------

    def view(self, job_id: str) -> AiRunView:
        run = self._runs.get_run(job_id)
        if run is None:
            raise NotFoundError(f"AI job not found: {job_id}")
        return AiRunView(run, self._jobs.get(JobId(job_id)), self._runs.list_batches(job_id))

    def batch(self, job_id: str, batch_id: str) -> tuple[AiRunView, AiBatch]:
        view = self.view(job_id)
        found = next((b for b in view.batches if b.batch_id == batch_id), None)
        if found is None:
            raise NotFoundError(f"AI request not found: {batch_id}")
        return view, found

    def open_runs(self, group_id: str) -> list[AiRunView]:
        """Runs under way or waiting for the user, so that a reloaded page finds them again."""
        return [self.view(j) for j in self._runs.running_jobs(group_id)]

    def usage(self, group_id: str) -> list[AiUsage]:
        return self._runs.list_usage(group_id)

    # ---- starting ------------------------------------------------------------------------

    def start(
        self, dataset_id: str, kind: AiKind, targets: Sequence[str], options: Mapping[str, Any]
    ) -> tuple[AiRunView, list[str]]:
        """Prepare the requests and claim all that the grant covers. Sends nothing itself."""
        ds, _group = self._material.dataset_and_group(dataset_id)
        grant = self._grants.require(str(ds.group_id), slot_of(kind))
        prepared = (
            self._vlm.prepare(dataset_id, targets)
            if kind == AiKind.IMAGE
            else self._builder.prepare(dataset_id, kind, targets, options)
        )
        budget = min(grant.max_tokens, self._config.get_settings().max_budget_tokens)
        job = self._jobs.create(f"ai_{kind.value}", target_id=dataset_id)
        run = AiRun(
            job_id=str(job.job_id),
            group_id=str(ds.group_id),
            dataset_id=dataset_id,
            mode=kind,
            label=prepared.label,
            options=dict(options),
            scope={
                "import_ids": [str(i) for i in ds.import_ids],
                "start_ts_ms": ds.start_ts_ms,
                "end_ts_ms": ds.end_ts_ms,
            },
            source_fingerprint=prepared.drafts[0].request.source_fingerprint,
            max_budget=budget,
            context={"codes": prepared.codes},
            created_at_ms=int(time.time() * 1000),
        )
        batches = []
        for seq, d in enumerate(prepared.drafts, start=1):
            request = with_all_risks(d.request)
            text_hash, image_hash = hashes(request)
            batches.append(
                AiBatch(
                    batch_id=f"aib_{uuid.uuid4().hex[:12]}",
                    job_id=run.job_id,
                    phase=kind.value,
                    seq=seq,
                    label=d.label,
                    request=request,
                    preview_hash=text_hash,
                    image_hash=image_hash,
                    est_input_tokens=estimate_request_tokens(d.request.body, d.images),
                    max_output_tokens=self._config.get_slot(d.request.slot).max_output_tokens,
                    info=d.info,
                )
            )
        self._runs.save_run(run)
        self._runs.add_batches(batches)
        return self._claim(run.job_id, [b.batch_id for b in batches if not b.request.risks])

    def resume(self, job_id: str, accepted: Mapping[str, str]) -> tuple[AiRunView, list[str]]:
        """Send what failed or did not fit once more, plus requests the user looked at.

        `accepted` maps such a request to the hash of what was shown.
        """
        view = self.view(job_id)
        self._grants.require(view.run.group_id, slot_of(view.run.mode))
        self._require_fresh(view.run)
        ids: list[str] = []
        for b in view.batches:
            config = self._config.require_slot(b.request.slot)
            if b.status == AiBatchStatus.AWAITING:
                if b.batch_id not in accepted:
                    continue
                if accepted[b.batch_id] != b.preview_hash:
                    raise UnverifiedAiDispatchError("内容和你看到的不一样了，请重新查看后再确认")
            elif b.status not in _OPEN:
                continue
            else:
                self._refresh(b, config)
            ids.append(b.batch_id)
        if not ids:
            raise DomainError("没有可以继续的内容")
        self._runs.mark_confirmed(list(accepted))
        return self._claim(job_id, ids)

    def _refresh(self, batch: AiBatch, config: AiSlotConfig) -> None:
        """A retry uses today's settings, such as a raised output limit."""
        request = with_settings(batch.request, config)
        text_hash, image_hash = hashes(request)
        if text_hash != batch.preview_hash:
            self._runs.replace_request(
                batch.model_copy(
                    update={
                        "request": request,
                        "preview_hash": text_hash,
                        "image_hash": image_hash,
                    }
                )
            )
            if batch.confirmed:  # only settings changed; the words the user accepted are the same
                self._runs.mark_confirmed([batch.batch_id])

    def _claim(self, job_id: str, batch_ids: Sequence[str]) -> tuple[AiRunView, list[str]]:
        job = self._jobs.get(JobId(job_id))
        if job.status == ComputeStatus.RUNNING:
            raise DomainError("这个任务正在执行")
        if job.status in {ComputeStatus.FAILED, ComputeStatus.CANCELLED}:
            self._jobs.retry(JobId(job_id))
        claimed = self._runs.claim(batch_ids)
        self._jobs.start(JobId(job_id))
        if not claimed:  # everything waits for the user
            self._jobs.pause(JobId(job_id))
        return self.view(job_id), [b for b in batch_ids if b in claimed]

    def _require_fresh(self, run: AiRun) -> None:
        if self._material.fingerprint(run.dataset_id) != run.source_fingerprint:
            raise UnverifiedAiDispatchError("数据、机器人名单或成员设置有变化，请重新生成")

    # ---- execution -----------------------------------------------------------------------

    def execute(self, job_id: str, batch_ids: Sequence[str]) -> None:
        """Background entry point. Every finished request is stored right away."""
        if not batch_ids:
            return
        try:
            asyncio.run(self._send_all(job_id, batch_ids))
            self._settle(job_id)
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

    async def _send_all(self, job_id: str, batch_ids: Sequence[str]) -> None:
        view = self.view(job_id)
        run = view.run
        wanted = set(batch_ids)
        batches = [b for b in view.batches if b.batch_id in wanted]
        purse = _Purse(run.max_budget - run.spent_tokens)
        finished = 0
        gate = asyncio.Semaphore(max(1, self._config.get_slot(slot_of(run.mode)).concurrency))

        async def _one(batch: AiBatch) -> None:
            nonlocal finished
            status: AiBatchStatus
            code: str | None
            async with gate:
                if self._cancelled(job_id):
                    status, code = AiBatchStatus.FAILED, "CANCELLED"
                else:
                    status, code = await self._send_one(run, batch, purse)
                self._runs.finish_batch(batch.batch_id, status, error_code=code)
                finished += 1
                if not self._cancelled(job_id):
                    self._jobs.report_progress(JobId(job_id), 0.95 * finished / len(batches))

        await asyncio.gather(*(_one(b) for b in batches))

    async def _send_one(
        self, run: AiRun, batch: AiBatch, purse: _Purse
    ) -> tuple[AiBatchStatus, str | None]:
        """Send, check, and store one request. An unusable answer gets one more try."""
        request = batch.request
        code = "BUDGET"
        for _attempt in range(2):
            need = estimate_request_tokens(request.body, len(request.asset_hashes))
            need += batch.max_output_tokens
            if not purse.reserve(need):
                skipped = code == "BUDGET"
                return (AiBatchStatus.SKIPPED_BUDGET if skipped else AiBatchStatus.FAILED), code
            used = 0
            try:
                answer, used = await self._call(run, batch, request, need)
                if run.mode == AiKind.IMAGE:
                    self._vlm.store(run, batch, answer)
                else:
                    self._notes.store(run, batch, answer)
                return AiBatchStatus.SUCCEEDED, None
            except UnusableAnswerError as exc:
                code = "UNUSABLE_ANSWER"
                request = follow_up(batch.request, answer, exc.problems)
            except DomainError as exc:
                code = str(exc.details.get("category") or exc.code)
                used = used or int(exc.details.get("billed") or 0)
                if code not in _PASSING:
                    break
                await asyncio.sleep(2 if code.startswith("HTTP_") else 0)
            finally:
                purse.settle(need, used)
        return AiBatchStatus.FAILED, code

    async def _call(
        self, run: AiRun, batch: AiBatch, request: AiRequest, need: int
    ) -> tuple[str, int]:
        """One outbound call. Tokens count as soon as they are known, whatever happens next."""
        config = self._config.require_slot(request.slot)
        # A queued request may have waited for minutes: check everything again right before it.
        self._require_fresh(run)
        grant: AiGrant = self._grants.require(run.group_id, request.slot)
        if hashes(batch.request) != (batch.preview_hash, batch.image_hash):
            raise UnverifiedAiDispatchError("保存的内容和准备时不一致，没有发送")
        # What the user accepted is the stored request; a follow-up adds only the model's words.
        accepted = hashes(request)[0] if batch.confirmed else None
        ticket = self._binder.ticket(request, grant, accepted_hash=accepted)
        assets = self._vlm.load_assets(run, batch) if request.asset_hashes else None
        try:
            answer = await self._gateway.complete(
                request, ticket, timeout_s=config.timeout_s, assets=assets
            )
        except AiDispatchError as exc:
            if exc.details.get("category") in _BILLED_FAILURES:
                billed = int(exc.details.get("used_tokens") or need)
                self._runs.add_spent(run.job_id, billed)
                exc.details["billed"] = billed
            raise
        tokens = answer.input_tokens + answer.output_tokens
        self._runs.add_spent(run.job_id, tokens)
        return answer.text, tokens

    def _settle(self, job_id: str) -> None:
        """Finished, waiting for the user, or partly failed."""
        if self._cancelled(job_id):
            return
        view = self.view(job_id)
        if view.waiting:
            self._jobs.pause(JobId(job_id))
        elif open_ones := [b for b in view.batches if b.status in _OPEN]:
            self._fail(job_id, f"{len(open_ones)}/{len(view.batches)}")
        else:
            self._jobs.succeed(JobId(job_id))
