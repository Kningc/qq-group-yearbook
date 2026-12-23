"""OpenAI-compatible async client: the only module in the application that opens a connection."""

from __future__ import annotations

import base64
import copy
import hashlib
import ipaddress
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.ai.preview_binder import DispatchTicket, HashPreviewBinder
from app.ai.tokens import estimate_request_tokens, estimate_tokens
from app.domain.ai_models import AiCompletion, AiRequest, AiSlot
from app.domain.errors import (
    AiConfigError,
    AiDisabledError,
    AiDispatchError,
    UnverifiedAiDispatchError,
)

MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def _is_local_host(host: str) -> tuple[bool, bool]:
    """Return `(loopback, private_network)` for a literal address or a local name."""
    if host == "localhost" or host.endswith(".localhost"):
        return True, True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False, host.endswith(".local")
    return addr.is_loopback, addr.is_private


def normalize_base_url(raw: str) -> str:
    """Validate an endpoint. Plain HTTP is only accepted inside the local network."""
    url = raw.strip().rstrip("/")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port
    except ValueError:
        raise AiConfigError("服务地址格式不正确") from None
    if parts.scheme not in {"http", "https"} or not host:
        raise AiConfigError("服务地址必须以 https:// 开头（本机或内网可用 http://）")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise AiConfigError("服务地址不能包含账号、查询参数或片段，密钥请填在密钥栏")
    if parts.scheme == "http" and not any(_is_local_host(host)):
        raise AiConfigError("外网服务必须使用 https，避免聊天内容明文传输")
    return url


def url_origin(base_url: str) -> str:
    parts = urlsplit(base_url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return f"{parts.scheme}://{(parts.hostname or '').lower()}:{port}"


class OpenAiGateway:
    """Sends a request only when AI is on and a valid ticket covers that exact request."""

    def __init__(
        self,
        *,
        binder: HashPreviewBinder,
        is_enabled: Callable[[], bool],
        key_lookup: Callable[[AiSlot, str], str | None],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._binder = binder
        self._is_enabled = is_enabled
        self._key_lookup = key_lookup
        self._transport = transport

    async def complete(
        self,
        request: AiRequest,
        ticket: DispatchTicket | None,
        *,
        timeout_s: float,
        assets: Mapping[str, bytes] | None = None,
    ) -> AiCompletion:
        if not self._is_enabled():
            raise AiDisabledError("AI 功能未开启，没有发送任何请求")
        self._binder.redeem(request, ticket)
        base_url = normalize_base_url(request.base_url)
        body = self._with_images(request, assets or {})
        headers = {"Content-Type": "application/json"}
        key = self._key_lookup(request.slot, url_origin(base_url))
        if key:
            headers["Authorization"] = f"Bearer {key}"

        loopback, _ = _is_local_host(urlsplit(base_url).hostname or "")
        try:
            async with (
                httpx.AsyncClient(
                    timeout=timeout_s,
                    follow_redirects=False,
                    trust_env=not loopback,
                    transport=self._transport,
                ) as client,
                client.stream(
                    "POST", f"{base_url}/chat/completions", json=body, headers=headers
                ) as resp,
            ):
                if resp.status_code != 200:
                    raise AiDispatchError(
                        f"模型服务返回 HTTP {resp.status_code}",
                        details={"category": f"HTTP_{resp.status_code}"},
                    )
                raw = bytearray()
                async for chunk in resp.aiter_bytes():
                    raw += chunk
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise AiDispatchError(
                            "模型返回内容过大", details={"category": "RESPONSE_TOO_LARGE"}
                        )
        except httpx.TimeoutException:
            raise AiDispatchError("模型服务超时", details={"category": "TIMEOUT"}) from None
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
            # Never chain the cause: its text can contain request headers or upstream bodies.
            raise AiDispatchError(
                "无法连接模型服务", details={"category": "NETWORK_ERROR"}
            ) from None
        return self._parse(bytes(raw), request)

    @staticmethod
    def _with_images(request: AiRequest, assets: Mapping[str, bytes]) -> dict[str, Any]:
        """Replace `image_ref` parts by the confirmed bytes, checked against their hash."""
        if not request.asset_hashes:
            return request.body
        body = copy.deepcopy(request.body)
        for message in body["messages"]:
            if not isinstance(message["content"], list):
                continue
            for part in message["content"]:
                if part.get("type") != "image_ref":
                    continue
                digest = request.asset_hashes[int(part.pop("index"))]
                data = assets.get(digest)
                if data is None or hashlib.sha256(data).hexdigest() != digest:
                    raise UnverifiedAiDispatchError("图片与预览时不一致，拒绝发送")
                part["type"] = "image_url"
                part["image_url"] = {
                    "url": f"data:image/jpeg;base64,{base64.b64encode(data).decode()}"
                }
        return body

    @staticmethod
    def _parse(raw: bytes, request: AiRequest) -> AiCompletion:
        invalid = AiDispatchError("模型返回格式不正确", details={"category": "INVALID_RESPONSE"})
        try:
            data = httpx.Response(200, content=raw).json()
            choice = data["choices"][0]
            text = choice["message"].get("content")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise invalid from None
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}

        def _count(name: str, fallback: int, counts: Mapping[str, Any] = usage) -> int:
            value = counts.get(name)
            return value if isinstance(value, int) and value >= 0 else fallback

        # Checked before the text: a model cut off while thinking has written none.
        if choice.get("finish_reason") == "length":
            written = _count("completion_tokens", 0)
            nested = usage.get("completion_tokens_details")
            thought = _count("reasoning_tokens", 0, nested) if isinstance(nested, dict) else 0
            mostly_thought = thought * 2 > written > 0
            raise AiDispatchError(
                "模型输出被截断，请调高输出上限后重试",
                details={
                    "category": "THINKING_USED_OUTPUT" if mostly_thought else "OUTPUT_TRUNCATED",
                    "used_tokens": _count("prompt_tokens", 0) + written if written else 0,
                },
            )
        if not isinstance(text, str):
            raise invalid

        estimate = estimate_request_tokens(request.body, len(request.asset_hashes))
        return AiCompletion(
            text=text,
            input_tokens=_count("prompt_tokens", estimate),
            output_tokens=_count("completion_tokens", estimate_tokens(text)),
        )
