"""Views and confirmations exchanged between the AI services and the HTTP layer."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.ai_models import AiBatch, AiBatchStatus, AiRequest, AiRun, AiSlotConfig
from app.domain.entities import JobRecord
from app.domain.enums import ComputeStatus


@dataclass(frozen=True)
class BatchConfirmation:
    batch_id: str
    preview_hash: str
    image_hash: str | None = None


@dataclass(frozen=True)
class AiRunView:
    run: AiRun
    job: JobRecord
    batches: list[AiBatch]

    @property
    def current(self) -> list[AiBatch]:
        """Batches of the phase in progress. Once reduce exists, map batches are closed."""
        reduce = [b for b in self.batches if b.phase == "reduce"]
        return reduce or self.batches

    @property
    def awaiting_phase(self) -> str | None:
        """Phase that needs a confirmation now, or None."""
        waiting = [b for b in self.current if b.status == AiBatchStatus.AWAITING]
        if not waiting or self.job.status in {ComputeStatus.CANCELLED, ComputeStatus.RUNNING}:
            return None
        return waiting[0].phase


def map_coverage(run: AiRun, done: Sequence[AiBatch], total: int) -> dict[str, Any]:
    """Coverage of what was really read: failed and unsent batches do not count."""
    coverage = dict(run.context.get("coverage", {}))
    if len(done) == total:
        return coverage
    read = sum(int(b.coverage["read_messages"]) for b in done)
    coverage["read_messages"] = read
    coverage["coverage_ratio"] = round(read / max(1, int(coverage["total_messages"])), 6)
    coverage["fragments"] = sum(int(b.coverage["fragments"]) for b in done)
    coverage["read_days"] = min(
        int(coverage["read_days"]), sum(int(b.coverage["read_days"]) for b in done)
    )
    coverage.pop("by_kind", None)
    coverage["missing_batches"] = total - len(done)
    return coverage


def merged_evidence(done: Sequence[AiBatch]) -> dict[str, str]:
    """Messages a model really received: only confirmed batches that succeeded count."""
    return {
        alias: msg_id
        for b in done
        if b.confirmed and b.status == AiBatchStatus.SUCCEEDED
        for alias, msg_id in b.request.evidence.items()
    }


def rebind_request(request: AiRequest, config: AiSlotConfig) -> AiRequest:
    """The same request under today's settings; any difference changes its hash."""
    body = {
        k: v
        for k, v in request.body.items()
        if k not in {"model", "temperature", "response_format", "max_tokens"}
        and k != "max_completion_tokens"
    }
    body["model"] = config.model
    body[config.token_param] = config.max_output_tokens
    if config.temperature is not None:
        body["temperature"] = config.temperature
    if config.json_mode:
        body["response_format"] = {"type": "json_object"}
    return request.model_copy(
        update={"base_url": config.base_url, "model": config.model, "body": body}
    )
