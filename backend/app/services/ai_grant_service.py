"""The user's standing permission to send one group's masked chat to the configured models."""

from __future__ import annotations

import time

from app.domain.ai_models import AiGrant, AiSlot
from app.domain.errors import AiGrantError
from app.services.ai_config_service import AiConfigService
from app.storage.repos.ai_notes import SqliteAiGrantRepository


class AiGrantService:
    def __init__(self, *, repo: SqliteAiGrantRepository, config: AiConfigService) -> None:
        self._repo = repo
        self._config = config

    def _endpoint(self, slot: AiSlot) -> tuple[str, str] | None:
        config = self._config.get_slot(slot)
        return (config.base_url, config.model) if config.configured else None

    def current(self, group_id: str) -> AiGrant | None:
        return self._repo.get(group_id)

    def problem(self, group_id: str, slot: AiSlot) -> str | None:
        """Why a request to this model may not go out now, or None when it may."""
        grant = self._repo.get(group_id)
        if grant is None:
            return "这个群还没有授权使用 AI"
        if slot.value not in grant.endpoints:
            return "授权里不包括发送图片" if slot == AiSlot.VISION else "授权里不包括文字模型"
        if grant.endpoints[slot.value] != self._endpoint(slot):
            return "服务地址或模型换过了，需要重新授权"
        if self._config.get_settings().max_budget_tokens > grant.max_tokens:
            return "单次用量上限调高了，需要重新授权"
        return None

    def require(self, group_id: str, slot: AiSlot) -> AiGrant:
        self._config.require_enabled()
        self._config.require_slot(slot)
        problem = self.problem(group_id, slot)
        grant = self._repo.get(group_id)
        if problem or grant is None:
            raise AiGrantError(problem or "这个群还没有授权使用 AI")
        return grant

    def give(
        self,
        group_id: str,
        *,
        endpoints: dict[str, tuple[str, str]],
        max_tokens: int,
    ) -> AiGrant:
        """Store what the user saw and agreed to. It has to be what the settings say right now."""
        self._config.require_enabled()
        for slot in AiSlot:
            if slot.value in endpoints and endpoints[slot.value] != self._endpoint(slot):
                raise AiGrantError("设置刚刚改过，请重新看一遍再授权")
        if AiSlot.TEXT.value not in endpoints:
            raise AiGrantError("还没有配置文字模型")
        if max_tokens != self._config.get_settings().max_budget_tokens:
            raise AiGrantError("单次用量上限刚刚改过，请重新看一遍再授权")
        return self._repo.save(
            AiGrant(
                group_id=group_id,
                endpoints=endpoints,
                max_tokens=max_tokens,
                created_at_ms=int(time.time() * 1000),
            )
        )

    def withdraw(self, group_id: str) -> bool:
        return self._repo.delete(group_id)
