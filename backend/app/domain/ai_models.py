"""Value objects for the optional M5 AI layer (ADR-005)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import EvidenceTier

AI_TASK_VERSION = "5.0.6"
# Older drafts recorded every candidate message as evidence, also those that were never sent.
MIN_EVIDENCE_VERSION = (5, 0, 2)
MIN_PERSON_MESSAGES = 30


class AiSlot(StrEnum):
    """Independently configurable model slots."""

    MICROCOPY = "microcopy"
    MAP = "map"
    REDUCE = "reduce"
    ONDEMAND = "ondemand"
    VLM = "vlm"


class AiMode(StrEnum):
    MICROCOPY = "microcopy"
    MAPREDUCE = "mapreduce"
    ONDEMAND = "ondemand"
    REGENERATE = "regenerate"
    VLM = "vlm"


class ConfirmMode(StrEnum):
    STRICT = "strict"
    PREAUTHORIZED = "preauthorized"


class AiBatchStatus(StrEnum):
    AWAITING = "awaiting"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED_BUDGET = "skipped_budget"


class SectionKind(StrEnum):
    MICROCOPY = "microcopy"
    CLOSING = "closing"
    KEYWORD = "keyword"
    ATMOSPHERE = "atmosphere"
    STAGE = "stage"
    CHRONICLE = "chronicle"
    MEME = "meme"
    ROLE = "role"
    HIGHLIGHT = "highlight"
    INSIGHT = "insight"
    AWARD = "award"
    THEATRE = "theatre"


CREATIVE_KINDS = frozenset({SectionKind.AWARD, SectionKind.THEATRE})


class SectionStatus(StrEnum):
    PASSED = "passed"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


class ReviewDecision(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class AiSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: bool = False
    max_budget_tokens: int = 60_000
    default_confirm_mode: ConfirmMode = ConfirmMode.STRICT


class AiSlotConfig(BaseModel):
    """One model slot. The API key itself never lives here, only whether one is stored."""

    model_config = ConfigDict(frozen=True)

    slot: AiSlot
    base_url: str = ""
    model: str = ""
    timeout_s: float = 60.0
    concurrency: int = 2
    max_input_tokens: int = 8_000
    max_output_tokens: int = 2_000
    temperature: float | None = 0.6
    json_mode: bool = True
    token_param: str = "max_tokens"
    input_price: float = 0.0  # per million tokens, display only
    output_price: float = 0.0
    has_api_key: bool = False
    key_mask: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model)


class AiRequest(BaseModel):
    """Everything about one outbound call that the user confirms (never the API key)."""

    model_config = ConfigDict(frozen=True)

    slot: AiSlot
    phase: str
    base_url: str
    model: str
    body: dict[str, Any]
    asset_hashes: tuple[str, ...] = ()
    source_fingerprint: str = ""
    # Task-local id -> message id of exactly the messages in this request. Local, never sent.
    evidence: dict[str, str] = Field(default_factory=dict)


class AiCompletion(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    input_tokens: int
    output_tokens: int


class AiIssue(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    message: str
    blocking: bool = True


class AiQuote(BaseModel):
    model_config = ConfigDict(frozen=True)

    msg_id: str
    text: str
    member_key: str | None = None
    time_label: str = ""


class TheatreLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    speaker: str
    text: str


class AiSection(BaseModel):
    """One independently verified, reviewable, and publishable paragraph."""

    model_config = ConfigDict(frozen=True)

    section_id: str
    kind: SectionKind
    slot: str = "narrative"
    title: str = ""
    text: str = ""
    evidence_tier: EvidenceTier = EvidenceTier.AI_INTERPRETATION
    evidence_ids: tuple[str, ...] = ()
    evidence_labels: tuple[str, ...] = ()
    quotes: tuple[AiQuote, ...] = ()
    subject_member_key: str | None = None
    lines: tuple[TheatreLine, ...] = ()
    inference: tuple[str, ...] = ()
    status: SectionStatus = SectionStatus.BLOCKED
    requires_human_review: bool = False
    review: ReviewDecision = ReviewDecision.PENDING
    issues: tuple[AiIssue, ...] = ()
    edited: bool = False

    @property
    def publishable(self) -> bool:
        if self.status != SectionStatus.PASSED or self.review == ReviewDecision.REJECTED:
            return False
        return not self.requires_human_review or self.review == ReviewDecision.APPROVED


class AiArtifact(BaseModel):
    """One immutable-by-content version of generated copy; versions share a lineage."""

    model_config = ConfigDict(frozen=True)

    artifact_id: str
    lineage_id: str
    version: int
    group_id: str
    dataset_id: str
    job_id: str | None = None
    mode: AiMode
    label: str
    scope: dict[str, Any] = Field(default_factory=dict)
    sections: tuple[AiSection, ...] = ()
    coverage: dict[str, Any] = Field(default_factory=dict)
    stats: dict[str, dict[str, str]] = Field(default_factory=dict)
    authorized_msg_ids: tuple[str, ...] = ()
    vlm_cache_version: int | None = None
    task_version: str = AI_TASK_VERSION
    origin: str = "generated"  # generated | edited | regenerated
    created_at_ms: int = 0


def has_reliable_evidence(task_version: str) -> bool:
    """False for drafts whose list of sent messages cannot be trusted; they must be regenerated."""
    parts = task_version.split(".")
    return all(p.isdigit() for p in parts) and tuple(map(int, parts)) >= MIN_EVIDENCE_VERSION


class AiRun(BaseModel):
    """Job-level context: pseudonym table, evidence aliases, budget, and source fingerprint."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    group_id: str
    dataset_id: str
    mode: AiMode
    label: str
    confirm_mode: ConfirmMode
    options: dict[str, Any] = Field(default_factory=dict)
    scope: dict[str, Any] = Field(default_factory=dict)
    source_fingerprint: str
    max_budget: int
    spent_tokens: int = 0
    preauth_hash: str | None = None
    preauth_confirmed: bool = False
    grant_endpoints: dict[str, tuple[str, str]] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    artifact_id: str | None = None
    created_at_ms: int = 0


class AiBatch(BaseModel):
    """One outbound request with its own preview hash and retry state."""

    model_config = ConfigDict(frozen=True)

    batch_id: str
    job_id: str
    phase: str
    seq: int
    label: str
    request: AiRequest
    preview_hash: str
    image_hash: str | None = None
    est_input_tokens: int
    max_output_tokens: int
    status: AiBatchStatus = AiBatchStatus.AWAITING
    confirmed: bool = False
    attempts: int = 0
    used_tokens: int = 0
    result: dict[str, Any] | None = None
    error_code: str | None = None
    coverage: dict[str, Any] = Field(default_factory=dict)
    updated_at_ms: int = 0


class VlmCaption(BaseModel):
    model_config = ConfigDict(frozen=True)

    group_id: str
    md5: str
    model_id: str
    caption: str
    meme_tag: str = ""
    asset_hash: str = ""
    task_version: str = AI_TASK_VERSION
    created_at_ms: int = 0
