"""Request/response DTOs for the AI layer. No response model has a field for an API key."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.domain.ai_models import AiBatchStatus, AiKind, AiSlot, AiTone
from app.domain.enums import ComputeStatus


class AiSlotDto(BaseModel):
    slot: AiSlot
    configured: bool
    base_url: str
    model: str
    timeout_s: float
    concurrency: int
    max_input_tokens: int
    max_output_tokens: int
    temperature: float | None
    json_mode: bool
    token_param: str
    has_api_key: bool
    key_mask: str


class AiConfigResponse(BaseModel):
    enabled: bool
    max_budget_tokens: int
    tone: AiTone
    slots: list[AiSlotDto]


class AiSettingsPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    max_budget_tokens: int | None = Field(default=None, ge=2_000, le=5_000_000)
    tone: AiTone | None = None


class AiSlotPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=200)
    api_key: SecretStr | None = Field(default=None, max_length=500)
    clear_api_key: bool = False
    timeout_s: float | None = Field(default=None, ge=1, le=600)
    concurrency: int | None = Field(default=None, ge=1, le=8)
    max_input_tokens: int | None = Field(default=None, ge=2_500, le=200_000)
    max_output_tokens: int | None = Field(default=None, ge=100, le=32_000)
    temperature: float | None = Field(default=None, ge=0, le=2)
    json_mode: bool | None = None
    token_param: Literal["max_tokens", "max_completion_tokens"] | None = None


class AiEndpointDto(BaseModel):
    slot: AiSlot
    base_url: str
    model: str


class AiGrantDto(BaseModel):
    """What the user allowed for one group, and whether it still covers today's settings."""

    granted: bool
    #: Why nothing may be sent right now. None when texts may be sent.
    problem: str | None = None
    #: The same for pictures.
    image_problem: str | None = None
    endpoints: list[AiEndpointDto] = Field(default_factory=list)
    max_tokens: int = 0
    created_at_ms: int = 0


class AiGrantRequest(BaseModel):
    """Exactly what the dialog showed; refused when the settings say something else by now."""

    model_config = ConfigDict(extra="forbid")

    endpoints: list[AiEndpointDto] = Field(min_length=1, max_length=2)
    max_tokens: int


class AiGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: AiKind
    #: Event ids, `a|b` pairs, member keys, words, image MD5s, or one plan id.
    targets: list[str] = Field(default_factory=list, max_length=200)
    tone: AiTone | None = None
    awards: bool = False
    theatre: bool = False
    theatre_world: str = Field(default="", max_length=300)


class AiPrivacyRiskDto(BaseModel):
    kind: Literal["contact", "account", "placeholder", "invisible"]
    where: str
    excerpt: str


class AiBatchDto(BaseModel):
    batch_id: str
    label: str
    target: str
    status: AiBatchStatus
    preview_hash: str
    risks: list[AiPrivacyRiskDto] = Field(default_factory=list)
    est_input_tokens: int
    used_tokens: int
    error_code: str | None


class AiJobResponse(BaseModel):
    job_id: str
    dataset_id: str
    kind: AiKind
    label: str
    status: ComputeStatus
    progress: float
    max_budget_tokens: int
    spent_tokens: int
    created_at_ms: int
    batches: list[AiBatchDto]


class AiAcceptDto(BaseModel):
    batch_id: str
    preview_hash: str


class AiResumeRequest(BaseModel):
    """Requests the user looked at and sends although masking left something behind."""

    model_config = ConfigDict(extra="forbid")

    accepted: list[AiAcceptDto] = Field(default_factory=list, max_length=200)


class AiRequestImageDto(BaseModel):
    md5: str
    asset_hash: str
    data_uri: str


class AiRequestResponse(BaseModel):
    """One request exactly as it was or will be sent, plus the exact image bytes."""

    label: str
    base_url: str
    model: str
    body: dict[str, Any]
    images: list[AiRequestImageDto] = Field(default_factory=list)


class AiUsageDto(BaseModel):
    job_id: str
    kind: str
    label: str
    status: ComputeStatus
    sent: int
    spent_tokens: int
    created_at_ms: int
    #: False for runs of older versions, which cannot be opened any more.
    current: bool


class AiNoteQuoteDto(BaseModel):
    msg_id: str
    text: str
    sender: str
    time_label: str


class AiNoteDto(BaseModel):
    """AI words about one thing, with the names used on this machine."""

    kind: AiKind
    target_id: str
    title: str
    text: str
    quip: str
    quotes: list[AiNoteQuoteDto]
    score: int | None
    keep: bool
    #: Reports: chosen candidates, chapter openers, awards, and the scene.
    data: dict[str, Any]
    hidden: bool
    edited: bool
    can_undo: bool
    read_messages: int
    updated_at_ms: int


class AiNotePatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: AiKind
    target_id: str = Field(max_length=300)
    title: str | None = Field(default=None, max_length=200)
    text: str | None = Field(default=None, max_length=4_000)
    quip: str | None = Field(default=None, max_length=300)
    keep: bool | None = None
    hidden: bool | None = None
    undo: bool = False


class AiClearResponse(BaseModel):
    removed: int


class VlmCandidateDto(BaseModel):
    md5: str
    kind: str
    count: int
    has_local: bool
    caption: str | None
    meme_tag: str | None


class GroupDeleteResponse(BaseModel):
    deleted: bool
    frozen_reports_deleted: int
