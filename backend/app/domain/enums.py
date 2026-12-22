"""Domain enumerations aligned with the single source of truth specification."""

from __future__ import annotations

from enum import StrEnum


class AvailabilityStatus(StrEnum):
    """Six-state metric availability contract."""

    OK = "OK"
    VALID_ZERO = "VALID_ZERO"
    MISSING_FIELD = "MISSING_FIELD"
    INSUFFICIENT_SAMPLE = "INSUFFICIENT_SAMPLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NOT_COMPUTED = "NOT_COMPUTED"


class ComputeStatus(StrEnum):
    """Unified long-running job and computation status."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class InteractionScope(StrEnum):
    """Four-way explicit interaction partition (all = human_only + bot_human + bot_bot)."""

    ALL = "all"
    HUMAN_ONLY = "human_only"
    BOT_HUMAN = "bot_human"
    BOT_BOT = "bot_bot"


class EvidenceTier(StrEnum):
    """Evidence classification; AI output is split into interpretation and creation (ADR-005)."""

    RECORDED_FACT = "recorded_fact"
    ALGORITHMIC_INFERENCE = "algorithmic_inference"
    AI_GENERATION = "ai_generation"  # older records only
    AI_INTERPRETATION = "ai_interpretation"
    AI_CREATIVE = "ai_creative"


class ExportTimeSource(StrEnum):
    """Origin of an import's export timestamp."""

    DECLARED_IN_FILE = "declared_in_file"
    USER_CONFIRMED = "user_confirmed"
    PARSED_FROM_DIR_NAME = "parsed_from_dir_name"
    FILE_MTIME = "file_mtime"
    UNKNOWN = "unknown"


class TimeConfidence(StrEnum):
    """Trust level of export/observation timestamps."""

    HIGH = "high"
    INFERRED = "inferred"
    LOW = "low"
    UNKNOWN = "unknown"


class SourceType(StrEnum):
    """Supported QCE container types."""

    CHUNKED_JSONL = "chunked_jsonl"
    SINGLE_JSON = "single_json"


class ImportStatus(StrEnum):
    """Two-phase commit status for physical imports."""

    STAGING = "staging"
    COMMITTED = "committed"
    FAILED = "failed"


class SnapshotStatus(StrEnum):
    """Dual-state recap snapshot lifecycle."""

    EDITING = "editing"
    FROZEN = "frozen"


class DisplayMode(StrEnum):
    """Context in which a member display name or message is rendered."""

    WORKBENCH = "WORKBENCH"
    SHARE = "SHARE"
    AI = "AI"


class MetricLayer(StrEnum):
    """Incremental measure DAG layers."""

    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


class MetricClass(StrEnum):
    """Three-class media and metric isolation boundary."""

    FACT = "FACT"
    ASSET_AVAILABILITY = "ASSET_AVAILABILITY"
    VISUAL = "VISUAL"


class ElementType(StrEnum):
    """QCE content.elements element types."""

    TEXT = "text"
    MARKDOWN = "markdown"
    IMAGE = "image"
    FACE = "face"
    MARKET_FACE = "market_face"
    REPLY = "reply"
    AT = "at"
    JSON = "json"
    VIDEO = "video"
    AUDIO = "audio"
    FILE = "file"
    FORWARD = "forward"
    INLINE_KEYBOARD = "inline_keyboard"
    WALLET = "wallet"
    SYSTEM = "system"
    UNKNOWN = "unknown"


class MemberObservationField(StrEnum):
    """Observed member attributes tracked per import."""

    GROUP_CARD = "group_card"
    NICKNAME = "nickname"
    TITLE = "title"


class LexiconRuleType(StrEnum):
    """Group-scoped Chinese lexicon governance rule types."""

    MERGE = "merge"
    SPLIT = "split"
    ALIAS = "alias"
    EXCLUDE = "exclude"


class LexiconAction(StrEnum):
    """Audited lexicon mutation actions supporting multi-step undo."""

    ADD = "add"
    REMOVE = "remove"
    UNDO = "undo"
