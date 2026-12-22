"""Binds every outbound request to exactly what the user confirmed (ADR-005 §2)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.domain.ai_models import AI_TASK_VERSION, AiRequest
from app.domain.contracts import PreviewBindingRequest, compute_preview_hash, verify_preview_hash
from app.domain.errors import AiBudgetError, UnverifiedAiDispatchError

AUTHORIZED_CHAIN = ("map", "reduce")


def text_binding(req: AiRequest, max_budget: int) -> PreviewBindingRequest:
    """Binding for the text part: full request body, endpoint, model, sources, and budget."""
    return PreviewBindingRequest(
        canonical_payload={
            "phase": req.phase,
            "slot": req.slot.value,
            "request": req.body,
            "source_fingerprint": req.source_fingerprint,
        },
        model_id=req.model,
        base_url=req.base_url,
        max_budget=float(max_budget),
        task_version=AI_TASK_VERSION,
    )


def image_binding(req: AiRequest, max_budget: int) -> PreviewBindingRequest:
    """Separate binding for the exact image bytes of a recognition request."""
    return PreviewBindingRequest(
        canonical_payload={"phase": f"{req.phase}:images", "count": len(req.asset_hashes)},
        model_id=req.model,
        base_url=req.base_url,
        asset_hashes=req.asset_hashes,
        max_budget=float(max_budget),
        task_version=AI_TASK_VERSION,
    )


def grant_binding(
    first_hashes: Sequence[str],
    endpoints: Mapping[str, tuple[str, str]],
    source_fingerprint: str,
    max_budget: int,
) -> PreviewBindingRequest:
    """Binding for a pre-authorized run: inputs, every endpoint, the chain, and the budget."""
    return PreviewBindingRequest(
        canonical_payload={
            "phase": "preauthorized",
            "chain": list(AUTHORIZED_CHAIN),
            "first_hashes": list(first_hashes),
            "endpoints": {k: list(v) for k, v in sorted(endpoints.items())},
            "source_fingerprint": source_fingerprint,
        },
        model_id="|".join(endpoints[k][1] for k in sorted(endpoints)),
        base_url="|".join(endpoints[k][0] for k in sorted(endpoints)),
        max_budget=float(max_budget),
        task_version=AI_TASK_VERSION,
    )


@dataclass(frozen=True)
class DispatchTicket:
    """Proof of confirmation. Only a `PreviewBinder` can mint one the gateway accepts."""

    preview_hash: str
    image_hash: str | None
    max_budget: int
    seal: str


@dataclass(frozen=True)
class RunGrant:
    """A confirmed pre-authorization for one run."""

    endpoints: Mapping[str, tuple[str, str]]
    source_fingerprint: str
    max_budget: int


class HashPreviewBinder:
    """Computes preview hashes, checks confirmations, and issues sealed dispatch tickets."""

    def __init__(self) -> None:
        self._secret = secrets.token_bytes(32)

    def compute_hash(self, req: PreviewBindingRequest) -> str:
        return compute_preview_hash(req)

    def verify(self, req: PreviewBindingRequest, confirmed_hash: str | None) -> str:
        return verify_preview_hash(req, confirmed_hash)

    def preview_hashes(self, req: AiRequest, max_budget: int) -> tuple[str, str | None]:
        text = compute_preview_hash(text_binding(req, max_budget))
        if not req.asset_hashes:
            return text, None
        return text, compute_preview_hash(image_binding(req, max_budget))

    def _seal(self, text_hash: str, image_hash: str | None, max_budget: int) -> str:
        message = f"{text_hash}:{image_hash}:{max_budget}".encode()
        return hmac.new(self._secret, message, hashlib.sha256).hexdigest()

    def ticket(
        self,
        req: AiRequest,
        max_budget: int,
        *,
        confirmed_hash: str | None,
        confirmed_image_hash: str | None = None,
    ) -> DispatchTicket:
        """Issue a ticket for a request the user confirmed; text and images count separately."""
        text = verify_preview_hash(text_binding(req, max_budget), confirmed_hash)
        image = None
        if req.asset_hashes:
            image = verify_preview_hash(image_binding(req, max_budget), confirmed_image_hash)
        return DispatchTicket(text, image, max_budget, self._seal(text, image, max_budget))

    def ticket_from_grant(
        self, req: AiRequest, grant: RunGrant, *, committed_tokens: int, request_tokens: int
    ) -> DispatchTicket:
        """Issue a ticket for a derived request that stays inside a pre-authorized run."""
        allowed = grant.endpoints.get(req.phase)
        if (
            req.phase not in AUTHORIZED_CHAIN
            or allowed != (req.base_url, req.model)
            or req.source_fingerprint != grant.source_fingerprint
            or req.asset_hashes
        ):
            raise UnverifiedAiDispatchError("请求超出预授权范围，已停止发送，请重新预览")
        if committed_tokens + request_tokens > grant.max_budget:
            raise AiBudgetError("后续阶段会超出预授权预算，已停止发送")
        text = compute_preview_hash(text_binding(req, grant.max_budget))
        return DispatchTicket(
            text, None, grant.max_budget, self._seal(text, None, grant.max_budget)
        )

    def redeem(self, req: AiRequest, ticket: DispatchTicket | None) -> None:
        """Last check before the network: the ticket is genuine and matches this very request."""
        if ticket is None:
            raise UnverifiedAiDispatchError("没有预览确认，拒绝发送")
        expected = self._seal(ticket.preview_hash, ticket.image_hash, ticket.max_budget)
        if not hmac.compare_digest(expected, ticket.seal):
            raise UnverifiedAiDispatchError("预览确认无效，拒绝发送")
        verify_preview_hash(text_binding(req, ticket.max_budget), ticket.preview_hash)
        if req.asset_hashes:
            verify_preview_hash(image_binding(req, ticket.max_budget), ticket.image_hash)
