"""Binds every outbound request to what the user allowed (ADR-005 §3)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass

from app.domain.ai_models import AI_TASK_VERSION, AiGrant, AiRequest
from app.domain.contracts import PreviewBindingRequest, compute_preview_hash, verify_preview_hash
from app.domain.errors import AiGrantError, UnverifiedAiDispatchError


def text_binding(req: AiRequest) -> PreviewBindingRequest:
    """Binding for the text part: full request body, endpoint, model, sources, and risks."""
    return PreviewBindingRequest(
        canonical_payload={
            "phase": req.phase,
            "slot": req.slot.value,
            "request": req.body,
            "source_fingerprint": req.source_fingerprint,
            "risks": [r.model_dump() for r in req.risks],
        },
        model_id=req.model,
        base_url=req.base_url,
        max_budget=0,
        task_version=AI_TASK_VERSION,
    )


def image_binding(req: AiRequest) -> PreviewBindingRequest:
    """Separate binding for the exact image bytes of a recognition request."""
    return PreviewBindingRequest(
        canonical_payload={"phase": f"{req.phase}:images", "count": len(req.asset_hashes)},
        model_id=req.model,
        base_url=req.base_url,
        asset_hashes=req.asset_hashes,
        max_budget=0,
        task_version=AI_TASK_VERSION,
    )


def hashes(req: AiRequest) -> tuple[str, str | None]:
    text = compute_preview_hash(text_binding(req))
    return text, compute_preview_hash(image_binding(req)) if req.asset_hashes else None


@dataclass(frozen=True)
class DispatchTicket:
    """Proof of permission. Only a `HashPreviewBinder` can mint one the gateway accepts."""

    preview_hash: str
    image_hash: str | None
    seal: str


class HashPreviewBinder:
    """Checks a request against the user's grant and issues sealed dispatch tickets."""

    def __init__(self) -> None:
        self._secret = secrets.token_bytes(32)

    def _seal(self, text_hash: str, image_hash: str | None) -> str:
        message = f"{text_hash}:{image_hash}".encode()
        return hmac.new(self._secret, message, hashlib.sha256).hexdigest()

    def ticket(
        self, req: AiRequest, grant: AiGrant, *, accepted_hash: str | None = None
    ) -> DispatchTicket:
        """Issue a ticket for a request inside the grant.

        A request with something masking left behind also needs the hash of exactly what the user
        looked at and accepted.
        """
        if grant.endpoints.get(req.slot.value) != (req.base_url, req.model):
            raise AiGrantError("服务地址或模型和授权时不同，没有发送")
        text, image = hashes(req)
        if req.risks:
            if accepted_hash is None:
                raise UnverifiedAiDispatchError("这一份里有没遮干净的内容，要你确认后才会发出")
            verify_preview_hash(text_binding(req), accepted_hash)
        return DispatchTicket(text, image, self._seal(text, image))

    def redeem(self, req: AiRequest, ticket: DispatchTicket | None) -> None:
        """Last check before the network: the ticket is genuine and matches this very request."""
        if ticket is None:
            raise UnverifiedAiDispatchError("没有授权，拒绝发送")
        expected = self._seal(ticket.preview_hash, ticket.image_hash)
        if not hmac.compare_digest(expected, ticket.seal):
            raise UnverifiedAiDispatchError("授权无效，拒绝发送")
        verify_preview_hash(text_binding(req), ticket.preview_hash)
        if req.asset_hashes:
            verify_preview_hash(image_binding(req), ticket.image_hash)
