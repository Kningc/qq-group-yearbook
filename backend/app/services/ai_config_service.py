"""AI switch, model slots, and API keys. Keys go in, but never come back out."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.ai.gateway import normalize_base_url, url_origin
from app.domain.ai_models import AiSettings, AiSlot, AiSlotConfig, AiTone
from app.domain.errors import AiConfigError, AiDisabledError
from app.storage.repos.ai_config import SqliteAiConfigRepository
from app.storage.secret_store import LocalSecretStore, mask_key

_OLD_SLOTS = ("microcopy", "map", "reduce")


class AiConfigService:
    def __init__(
        self,
        *,
        config_repo: SqliteAiConfigRepository,
        secrets: LocalSecretStore,
        enabled_by_default: bool = False,
    ) -> None:
        self._repo = config_repo
        self._secrets = secrets
        self._default = AiSettings(enabled=enabled_by_default)

    def get_settings(self) -> AiSettings:
        return self._repo.get_settings() or self._default

    def is_enabled(self) -> bool:
        return self.get_settings().enabled

    def require_enabled(self) -> AiSettings:
        settings = self.get_settings()
        if not settings.enabled:
            raise AiDisabledError("AI 功能未开启，请先在“AI 设置”里开启")
        return settings

    def update_settings(
        self,
        *,
        enabled: bool | None = None,
        max_budget_tokens: int | None = None,
        tone: AiTone | None = None,
    ) -> AiSettings:
        changes = {
            "enabled": enabled,
            "max_budget_tokens": max_budget_tokens,
            "tone": tone,
        }
        return self._repo.save_settings(
            self.get_settings().model_copy(
                update={k: v for k, v in changes.items() if v is not None}
            )
        )

    def get_slot(self, slot: AiSlot) -> AiSlotConfig:
        config = self._repo.get_slot(slot)
        key = self.lookup_key(slot, url_origin(config.base_url)) if config.base_url else None
        return config.model_copy(
            update={"has_api_key": key is not None, "key_mask": mask_key(key) if key else ""}
        )

    def list_slots(self) -> list[AiSlotConfig]:
        return [self.get_slot(s) for s in AiSlot]

    def require_slot(self, slot: AiSlot) -> AiSlotConfig:
        config = self.get_slot(slot)
        if not config.configured:
            name = "识图模型" if slot == AiSlot.VISION else "文字模型"
            raise AiConfigError(f"{name}还没有配置，请在“AI 设置”里填写服务地址和模型名")
        return config

    def lookup_key(self, slot: AiSlot, origin: str) -> str | None:
        return self._secrets.get(slot.value, origin)

    def update_slot(
        self,
        slot: AiSlot,
        changes: Mapping[str, Any],
        *,
        api_key: str | None = None,
        clear_api_key: bool = False,
    ) -> AiSlotConfig:
        """Save one slot. Moving it to another server drops the key given for the old one."""
        old = self._repo.get_slot(slot)
        base_url = str(changes.get("base_url", old.base_url)).strip()
        base_url = normalize_base_url(base_url) if base_url else ""
        config = old.model_copy(
            update={
                **changes,
                "base_url": base_url,
                "model": str(changes.get("model", old.model)).strip(),
            }
        )
        origin = url_origin(base_url) if base_url else ""
        old_origin = url_origin(old.base_url) if old.base_url else ""
        key = (api_key or "").strip()
        if key and not origin:
            raise AiConfigError("请先填写服务地址，再保存密钥")
        if key and (not key.isascii() or not key.isprintable() or " " in key):
            raise AiConfigError("密钥含有不支持的字符")
        # Everything is valid from here on: a rejected change must not cost the stored key.
        # Stopping between the two writes is safe, because a key only works for its own origin.
        self._repo.save_slot(config)
        if key:
            self._secrets.put(slot.value, origin, key)
        elif clear_api_key or origin != old_origin:
            self._secrets.delete(slot.value)
        if slot == AiSlot.TEXT and (key or clear_api_key or origin != old_origin):
            # Earlier versions kept a copy of the key for each of these steps.
            for name in _OLD_SLOTS:
                self._secrets.delete(name)
        return self.get_slot(slot)
