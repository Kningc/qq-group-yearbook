"""Value objects for the optional AI layer (ADR-005)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import EvidenceTier

AI_TASK_VERSION = "6.0.0"
MIN_PERSON_MESSAGES = 30


class AiSlot(StrEnum):
    """The two models. Values are the names earlier versions stored them under."""

    TEXT = "ondemand"
    VISION = "vlm"


class AiKind(StrEnum):
    """What the AI writes. All but images, reports, and personal pages becomes a note on a page."""

    MOMENT = "moment"
    PAIR = "pair"
    MEMBER = "member"
    MBTI = "mbti"
    COMPARE = "compare"
    OVERVIEW = "overview"
    TERM = "term"
    IMAGE = "image"
    REPORT = "report"
    PAGE = "page"


class AiTone(StrEnum):
    ROAST = "roast"
    WARM = "warm"
    PLAIN = "plain"


class AiBatchStatus(StrEnum):
    AWAITING = "awaiting"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED_BUDGET = "skipped_budget"


class SectionKind(StrEnum):
    """Kinds of copy stored inside a report. All but the last two come from older versions."""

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


class AiSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: bool = False
    max_budget_tokens: int = 300_000
    tone: AiTone = AiTone.ROAST


class AiSlotConfig(BaseModel):
    """One model. The API key itself never lives here, only whether one is stored."""

    model_config = ConfigDict(frozen=True)

    slot: AiSlot
    base_url: str = ""
    model: str = ""
    timeout_s: float = 180.0
    concurrency: int = 2
    max_input_tokens: int = 16_000
    max_output_tokens: int = 8_000
    temperature: float | None = None
    json_mode: bool = True
    token_param: str = "max_tokens"
    has_api_key: bool = False
    key_mask: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model)


class AiGrant(BaseModel):
    """The user's standing permission for one group: where masked chat may go, and how much."""

    model_config = ConfigDict(frozen=True)

    group_id: str
    #: Slot name -> (service address, model). A slot that is missing may not be used.
    endpoints: dict[str, tuple[str, str]]
    max_tokens: int
    created_at_ms: int = 0


class PrivacyRisk(BaseModel):
    """Something in a request that masking did not remove. The user decides whether it goes out."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["contact", "account", "placeholder", "invisible"]
    # Task-local message id, or empty for text that belongs to no message.
    where: str = ""
    excerpt: str


class AiRequest(BaseModel):
    """Everything about one outbound call (never the API key)."""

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
    # Local as well. Content with risks is never covered by the grant alone.
    risks: tuple[PrivacyRisk, ...] = ()


class AiCompletion(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    input_tokens: int
    output_tokens: int


class AiQuote(BaseModel):
    """Words a member really said, checked against the message."""

    model_config = ConfigDict(frozen=True)

    msg_id: str
    text: str
    member_key: str | None = None
    time_label: str = ""


class TheatreLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    speaker: str
    text: str


def note_scope(kind: AiKind, window: tuple[int | None, int | None]) -> str:
    """Which part of the time a note describes; empty for all of it.

    A moment is the same conversation in every dataset that contains it, and a report belongs to
    one dataset anyway. Everything else reads differently for another period.
    """
    if kind in {AiKind.MOMENT, AiKind.REPORT, AiKind.PAGE} or window == (None, None):
        return ""
    return "~".join("" if ts is None else str(ts) for ts in window)


class AiNoteVersion(BaseModel):
    """The words of a note. Members appear as `{{member:key}}`, so renames and hiding apply."""

    model_config = ConfigDict(frozen=True)

    title: str = ""
    text: str = ""
    quip: str = ""
    quotes: tuple[AiQuote, ...] = ()
    #: Moments: 1 (routine) to 5 (still talked about a year later).
    score: int | None = None
    #: Words: False for ones too ordinary to be worth a place.
    keep: bool = True
    #: Reports: the proposal itself, see `Reader.report`.
    data: dict[str, Any] = Field(default_factory=dict)
    edited: bool = False


class AiNote(BaseModel):
    """What the AI wrote about one thing on a page."""

    model_config = ConfigDict(frozen=True)

    group_id: str
    kind: AiKind
    target_id: str
    current: AiNoteVersion
    #: The wording before the last rewrite or edit, so that one step can be taken back.
    previous: AiNoteVersion | None = None
    #: The user prefers the page as it is without AI.
    hidden: bool = False
    #: Imports and time window of the dataset it was written for.
    import_ids: tuple[str, ...] = ()
    window: tuple[int | None, int | None] = (None, None)
    read_messages: int = 0
    model: str = ""
    updated_at_ms: int = 0

    @property
    def scope(self) -> str:
        return note_scope(self.kind, self.window)


class AiSection(BaseModel):
    """One piece of copy inside a report: an award, a scene, or text of an older version."""

    model_config = ConfigDict(frozen=True)

    section_id: str
    kind: SectionKind
    slot: str = "narrative"
    title: str = ""
    text: str = ""
    evidence_tier: EvidenceTier = EvidenceTier.AI_CREATIVE
    evidence_ids: tuple[str, ...] = ()
    evidence_labels: tuple[str, ...] = ()
    quotes: tuple[AiQuote, ...] = ()
    subject_member_key: str | None = None
    lines: tuple[TheatreLine, ...] = ()
    requires_human_review: bool = False
    edited: bool = False


class AiRun(BaseModel):
    """Job-level context: member codes, budget, and the fingerprint of everything behind it."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    group_id: str
    dataset_id: str
    mode: AiKind
    label: str
    options: dict[str, Any] = Field(default_factory=dict)
    scope: dict[str, Any] = Field(default_factory=dict)
    source_fingerprint: str
    max_budget: int
    spent_tokens: int = 0
    context: dict[str, Any] = Field(default_factory=dict)
    created_at_ms: int = 0


class AiBatch(BaseModel):
    """One outbound request with its own state. `info` says what it is about."""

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
    error_code: str | None = None
    info: dict[str, Any] = Field(default_factory=dict)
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
