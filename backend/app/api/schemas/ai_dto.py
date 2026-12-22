"""Request/response DTOs for the M5 AI layer. No response model has a field for an API key."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.api.schemas.studio_dto import RecapPlanDto
from app.domain.ai_models import (
    AiBatchStatus,
    AiMode,
    AiSlot,
    ConfirmMode,
    ReviewDecision,
    SectionKind,
    SectionStatus,
)
from app.domain.enums import ComputeStatus, EvidenceTier, InteractionScope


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
    input_price: float
    output_price: float
    has_api_key: bool
    key_mask: str


class AiConfigResponse(BaseModel):
    enabled: bool
    max_budget_tokens: int
    default_confirm_mode: ConfirmMode
    slots: list[AiSlotDto]


class AiSettingsPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    max_budget_tokens: int | None = Field(default=None, ge=2_000, le=5_000_000)
    default_confirm_mode: ConfirmMode | None = None


class AiSlotPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=200)
    api_key: SecretStr | None = Field(default=None, max_length=500)
    clear_api_key: bool = False
    timeout_s: float | None = Field(default=None, ge=1, le=600)
    concurrency: int | None = Field(default=None, ge=1, le=8)
    max_input_tokens: int | None = Field(default=None, ge=1_500, le=200_000)
    max_output_tokens: int | None = Field(default=None, ge=100, le=32_000)
    temperature: float | None = Field(default=None, ge=0, le=2)
    json_mode: bool | None = None
    token_param: Literal["max_tokens", "max_completion_tokens"] | None = None
    input_price: float | None = Field(default=None, ge=0, le=100_000)
    output_price: float | None = Field(default=None, ge=0, le=100_000)


class AiPeriodDto(BaseModel):
    start_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class AiPreviewRequest(BaseModel):
    """What to generate. Only the fields of the chosen mode are used."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["microcopy", "mapreduce", "ondemand"]
    confirm_mode: ConfirmMode | None = None
    max_budget_tokens: int | None = Field(default=None, ge=1_000, le=5_000_000)
    timezone: str | None = None
    interaction_scope: InteractionScope = InteractionScope.ALL
    start_ts_ms: int | None = None
    end_ts_ms: int | None = None
    use_captions: bool = False
    # microcopy
    modules: list[str] = Field(default_factory=list, max_length=12)
    member_key: str | None = None
    theme_id: str | None = None
    # mapreduce
    awards: bool = False
    theatre: bool = False
    theatre_style: Literal["campus", "fantasy", "mecha"] = "campus"
    theatre_world: str = Field(default="", max_length=300)
    # ondemand
    target: Literal["event", "pair", "compare"] | None = None
    event_id: str | None = None
    member_a: str | None = None
    member_b: str | None = None
    preset: Literal["halves", "adjacent_months", "adjacent_weeks", "custom"] | None = None
    anchor: str | None = None
    period_a: AiPeriodDto | None = None
    period_b: AiPeriodDto | None = None


class AiBatchConfirmationDto(BaseModel):
    batch_id: str
    preview_hash: str
    image_hash: str | None = None


class AiRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    confirmations: list[AiBatchConfirmationDto] = Field(default_factory=list, max_length=200)
    preauth_hash: str | None = None


class AiRetryRequest(BaseModel):
    batch_ids: list[str] | None = None


class AiPreviewImageDto(BaseModel):
    md5: str
    asset_hash: str
    data_uri: str


class AiBatchDto(BaseModel):
    batch_id: str
    phase: str
    seq: int
    label: str
    status: AiBatchStatus
    confirmed: bool
    preview_hash: str
    image_hash: str | None
    model: str
    base_url: str
    est_input_tokens: int
    max_output_tokens: int
    est_cost: float
    used_tokens: int
    attempts: int
    error_code: str | None
    coverage: dict[str, Any]


class AiBatchDetailResponse(BaseModel):
    """The request body exactly as it will be sent, plus the exact image bytes."""

    batch: AiBatchDto
    request_body: dict[str, Any]
    images: list[AiPreviewImageDto] = Field(default_factory=list)


class AiGrantStepDto(BaseModel):
    """One phase a single authorization would allow, exactly as bound by its hash."""

    phase: str
    base_url: str
    model: str


class AiJobResponse(BaseModel):
    job_id: str
    dataset_id: str
    mode: AiMode
    label: str
    status: ComputeStatus
    progress: float
    error_detail: str | None
    confirm_mode: ConfirmMode
    preauth_hash: str | None
    preauth_confirmed: bool
    grant: list[AiGrantStepDto]
    awaiting_phase: str | None
    max_budget_tokens: int
    spent_tokens: int
    coverage: dict[str, Any]
    artifact_id: str | None
    created_at_ms: int
    batches: list[AiBatchDto]


class AiIssueDto(BaseModel):
    code: str
    message: str
    blocking: bool


class AiQuoteDto(BaseModel):
    msg_id: str
    text: str
    time_label: str = ""


class AiTheatreLineDto(BaseModel):
    speaker: str
    text: str


class AiSectionDto(BaseModel):
    section_id: str
    kind: SectionKind
    slot: str
    title: str
    text: str
    evidence_tier: EvidenceTier
    evidence_ids: list[str]
    evidence_labels: list[str]
    quotes: list[AiQuoteDto]
    lines: list[AiTheatreLineDto]
    subject_member_key: str | None
    status: SectionStatus
    requires_human_review: bool
    review: ReviewDecision
    publishable: bool
    issues: list[AiIssueDto]
    edited: bool
    display: dict[str, Any]


class AiArtifactVersionDto(BaseModel):
    artifact_id: str
    version: int
    origin: str
    created_at_ms: int


class AiArtifactDto(BaseModel):
    artifact_id: str
    lineage_id: str
    version: int
    is_latest: bool
    dataset_id: str
    job_id: str | None
    mode: AiMode
    label: str
    origin: str
    in_scope: bool
    captions_stale: bool
    needs_regeneration: bool
    coverage: dict[str, Any]
    stats: dict[str, dict[str, str]]
    sections: list[AiSectionDto]
    created_at_ms: int


class AiArtifactDetailResponse(BaseModel):
    artifact: AiArtifactDto
    versions: list[AiArtifactVersionDto]


class AiSectionEditDto(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_id: str
    title: str | None = Field(default=None, max_length=200)
    text: str | None = Field(default=None, max_length=4_000)
    evidence_ids: list[str] | None = Field(default=None, max_length=100)
    quotes: list[AiQuoteDto] | None = Field(default=None, max_length=20)
    lines: list[AiTheatreLineDto] | None = Field(default=None, max_length=60)


class AiVerifyRequest(BaseModel):
    sections: list[AiSectionEditDto] = Field(default_factory=list, max_length=100)


class AiReviewRequest(BaseModel):
    section_id: str
    decision: ReviewDecision


class AiRegenerateRequest(BaseModel):
    section_id: str


class AiDeleteResponse(BaseModel):
    deleted_versions: int


class PlanAiAttachRequest(BaseModel):
    artifact_id: str
    section_ids: list[str] | None = None


class PlanAiSkippedDto(BaseModel):
    section_id: str
    reason: str


class PlanAiAttachResponse(BaseModel):
    plan: RecapPlanDto
    attached: int
    skipped: list[PlanAiSkippedDto]


class PlanAiPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    show_interpretation: bool | None = None
    show_awards: bool | None = None
    show_theatre: bool | None = None
    remove_section_ids: list[str] = Field(default_factory=list)


class VlmCandidateDto(BaseModel):
    md5: str
    kind: str
    count: int
    has_local: bool
    caption: str | None
    meme_tag: str | None


class VlmPreviewRequest(BaseModel):
    dataset_id: str
    md5s: list[str] = Field(min_length=1, max_length=200)


class VlmCaptionDto(BaseModel):
    md5: str
    model_id: str
    caption: str
    meme_tag: str
    created_at_ms: int


class VlmCaptionsResponse(BaseModel):
    group_id: str
    cache_version: int
    captions: list[VlmCaptionDto]


class VlmCacheClearResponse(BaseModel):
    removed: int


class GroupDeleteResponse(BaseModel):
    deleted: bool
    frozen_reports_deleted: int
