"""Core six-entity domain models, variants, and ingestion value objects.

Privacy invariant:
- CanonicalMessage and MemberProfile structurally omit `remark` and raw `sender.name`.
- MessageElement omits `reply.data.senderName`, `at.data.name`, and forward inner senders.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    ComputeStatus,
    ElementType,
    ExportTimeSource,
    ImportStatus,
    LexiconAction,
    LexiconRuleType,
    MemberObservationField,
    SnapshotStatus,
    SourceType,
    TimeConfidence,
)
from app.domain.ids import (
    DatasetId,
    GroupId,
    ImportId,
    JobId,
    MemberKey,
    MsgId,
    SnapshotId,
    VariantHash,
)


class ExportTimeInfo(BaseModel):
    """Export timestamp paired with its provenance and five-level trust tier."""

    model_config = ConfigDict(frozen=True)

    export_time_ms: int | None = None
    source: ExportTimeSource = ExportTimeSource.UNKNOWN
    confidence: TimeConfidence = TimeConfidence.UNKNOWN


class ImportCounts(BaseModel):
    """Six-layer message counting funnel (plus text/markdown split)."""

    model_config = ConfigDict(frozen=True)

    input_record_count: int = 0
    parsed_record_count: int = 0
    malformed_record_count: int = 0
    duplicate_record_count: int = 0
    unique_message_count: int = 0
    valid_message_count: int = 0
    text_elem_message_count: int = 0
    markdown_elem_message_count: int = 0
    analyzable_text_message_count: int = 0


class MalformedDiagnostic(BaseModel):
    """Diagnostic record for a skipped malformed line or mismatch."""

    model_config = ConfigDict(frozen=True)

    chunk_index: int
    line_no: int
    reason: str
    code: str = "MALFORMED_RECORD"


class SourceProbeResult(BaseModel):
    """Result of probing a QCE source before streaming ingestion."""

    model_config = ConfigDict(frozen=True)

    source_type: SourceType
    source_label: str
    peer_uid: str
    group_name: str
    manifest_hash: str
    export_time: ExportTimeInfo
    resource_root: str | None = None
    declared_total_messages: int | None = None
    chunk_count: int = 1


class MessageElement(BaseModel):
    """Sanitized representation of one item in content.elements (15 QCE types).

    Structurally excludes raw display names (`at.data.name`, `reply.data.senderName`,
    `forward` inner sender names, raw `system` remark-bearing text).
    """

    model_config = ConfigDict(frozen=True)

    elem_index: int
    elem_type: ElementType
    text: str | None = None
    md5: str | None = None
    sub_type: str | None = None
    size: int | None = None
    width: int | None = None
    height: int | None = None
    duration: int | None = None
    url: str | None = None
    target_uid: str | None = None
    target_uin: str | None = None
    at_type: int | None = None
    referenced_msg_id: MsgId | None = None
    face_id: str | None = None
    emoji_id: str | None = None
    emoji_package_id: str | None = None
    tab_name: str | None = None
    app_name: str | None = None
    bot_appid: str | None = None
    forward_message_count: int | None = None
    system_sub_type: str | None = None
    extra_json: dict[str, Any] = Field(default_factory=dict)


class LocalAssetCandidate(BaseModel):
    """Candidate reference to a local media file under resources/."""

    model_config = ConfigDict(frozen=True)

    md5: str
    asset_type: str
    sub_type: str | None = None
    relative_path: str
    declared_size: int | None = None
    width: int | None = None
    height: int | None = None


class CanonicalMessage(BaseModel):
    """Canonical group message fact (structurally free of remark & raw display names)."""

    model_config = ConfigDict(frozen=True)

    group_id: GroupId
    msg_id: MsgId
    variant_hash: VariantHash
    seq_raw: str
    seq_num: int | None = None
    ts_ms: int
    member_key: MemberKey
    raw_type: str
    is_system: bool
    is_recalled: bool
    is_valid: bool
    has_text_elem: bool
    has_markdown_elem: bool
    has_analyzable_text: bool
    clean_text: str
    char_count: int
    reply_to_msg_id: MsgId | None = None
    elements: tuple[MessageElement, ...] = ()
    at_member_keys: tuple[MemberKey, ...] = ()
    has_at_all: bool = False
    urls: tuple[str, ...] = ()
    emojis: tuple[str, ...] = ()


class ParsedRecord(BaseModel):
    """One parsed record emitted by QceSourceAdapter (no remark ever crosses this boundary)."""

    model_config = ConfigDict(frozen=True)

    message: CanonicalMessage
    sender_uid: str | None = None
    sender_uin: str | None = None
    sender_group_card: str | None = None
    sender_nickname: str | None = None
    sender_title: str | None = None
    bot_signals: tuple[str, ...] = ()
    asset_candidates: tuple[LocalAssetCandidate, ...] = ()
    chunk_index: int = 0
    line_no: int = 0
    source_order: int = 0


class Group(BaseModel):
    """Core entity 1: stable group identity and governance versions."""

    model_config = ConfigDict(frozen=True)

    group_id: GroupId
    peer_uid: str
    group_name: str
    timezone: str = "Asia/Shanghai"
    lexicon_version: int = 1
    bot_roster_version: int = 1
    identity_version: int = 1
    created_at_ms: int


class ImportRecord(BaseModel):
    """Core entity 2: physical import record with provenance and counts."""

    model_config = ConfigDict(frozen=True)

    import_id: ImportId
    group_id: GroupId
    source_type: SourceType
    source_label: str
    export_time_ms: int | None = None
    export_time_source: ExportTimeSource = ExportTimeSource.UNKNOWN
    export_time_confidence: TimeConfidence = TimeConfidence.UNKNOWN
    manifest_hash: str
    resource_root: str | None = None
    input_record_count: int = 0
    parsed_record_count: int = 0
    duplicate_record_count: int = 0
    status: ImportStatus = ImportStatus.STAGING
    diagnostics_json: dict[str, Any] = Field(default_factory=dict)
    imported_at_ms: int
    observed_group_name: str | None = None
    original_export_time_ms: int | None = None
    original_export_time_source: ExportTimeSource | None = None
    original_export_time_confidence: TimeConfidence | None = None
    export_time_confirmed_at_ms: int | None = None


class MessageVariant(BaseModel):
    """Version support table record preserving conflicting variants per message."""

    model_config = ConfigDict(frozen=True)

    group_id: GroupId
    msg_id: MsgId
    variant_hash: VariantHash
    is_recalled: bool
    is_system: bool
    has_analyzable_text: bool
    reply_to_msg_id: MsgId | None = None
    first_import_id: ImportId
    message: CanonicalMessage


class MessageSource(BaseModel):
    """Core entity 4: M:N traceability and variant binding between Message and Import."""

    model_config = ConfigDict(frozen=True)

    group_id: GroupId
    msg_id: MsgId
    import_id: ImportId
    variant_hash: VariantHash
    chunk_index: int
    line_no: int
    conflict_flag: bool = False
    conflict_detail_json: dict[str, Any] = Field(default_factory=dict)


class InteractionEdge(BaseModel):
    """Deduplicated explicit interaction edge at (group_id, msg_id, to_member) grain."""

    model_config = ConfigDict(frozen=True)

    group_id: GroupId
    msg_id: MsgId
    import_id: ImportId | None = None
    from_member: MemberKey
    to_member: MemberKey
    via_at: bool
    via_reply: bool
    is_self: bool
    is_all: bool
    latency_ms: int | None = None
    cross_window: bool = False


class MemberProfile(BaseModel):
    """Group member governance record (structurally has NO remark column)."""

    model_config = ConfigDict(frozen=True)

    group_id: GroupId
    member_key: MemberKey
    uid: str | None = None
    uin: str | None = None
    latest_group_card: str | None = None
    latest_nickname: str | None = None
    latest_title: str | None = None
    custom_display_name: str | None = None
    is_bot_candidate: bool = False
    bot_signals: tuple[str, ...] = ()
    is_bot_confirmed: bool = False
    hide_in_share: bool = False
    member_seq: int = 1


class MemberObservation(BaseModel):
    """Per-import member attribute observation with explicit trust tier."""

    model_config = ConfigDict(frozen=True)

    group_id: GroupId
    member_key: MemberKey
    import_id: ImportId
    field_type: MemberObservationField
    value: str
    observed_at_ms: int | None = None
    observed_time_source: ExportTimeSource = ExportTimeSource.UNKNOWN
    observed_time_confidence: TimeConfidence = TimeConfidence.UNKNOWN
    first_msg_ts_ms: int
    last_msg_ts_ms: int


class Dataset(BaseModel):
    """Core entity 5: logical analysis scope spanning one or more imports of a group."""

    model_config = ConfigDict(frozen=True)

    dataset_id: DatasetId
    group_id: GroupId
    name: str
    import_ids: tuple[ImportId, ...]
    start_ts_ms: int | None = None
    end_ts_ms: int | None = None
    filter_preset_json: dict[str, Any] = Field(default_factory=dict)
    created_at_ms: int


class AnalysisSnapshot(BaseModel):
    """Core entity 6: cached editing or frozen snapshot with 9-item version pins."""

    model_config = ConfigDict(frozen=True)

    snapshot_id: SnapshotId
    dataset_id: DatasetId
    status: SnapshotStatus
    version_pins_json: dict[str, Any]
    created_at_ms: int


class LocalAsset(BaseModel):
    """Stored local media asset indexed by (group_id, md5, import_id)."""

    model_config = ConfigDict(frozen=True)

    group_id: GroupId
    md5: str
    import_id: ImportId
    asset_type: str
    sub_type: str | None = None
    relative_path: str
    declared_size: int | None = None
    width: int | None = None
    height: int | None = None


class JobRecord(BaseModel):
    """Persistent long-running job state machine record."""

    model_config = ConfigDict(frozen=True)

    job_id: JobId
    job_type: str
    target_id: str | None = None
    status: ComputeStatus
    progress: float = 0.0
    checkpoint_json: dict[str, Any] = Field(default_factory=dict)
    error_detail: str | None = None
    created_at_ms: int
    updated_at_ms: int


class LexiconRule(BaseModel):
    """Persistent group-scoped lexicon governance rule (merge / split / alias / exclude)."""

    model_config = ConfigDict(frozen=True)

    rule_id: str
    group_id: GroupId
    rule_type: LexiconRuleType
    source_term: str
    target_terms: tuple[str, ...] = ()
    canonical_term: str | None = None
    active: bool = True
    version_added: int = 1
    created_at_ms: int


class LexiconHistoryEntry(BaseModel):
    """Audit trail entry for lexicon governance mutations supporting undo."""

    model_config = ConfigDict(frozen=True)

    history_id: str
    group_id: GroupId
    action: LexiconAction
    rule_id: str
    rule_type: LexiconRuleType
    source_term: str
    lexicon_version: int
    created_at_ms: int


class PinnedHighlight(BaseModel):
    """User-pinned highlight/memory/event snippet persisted for Recap Studio & AI."""

    model_config = ConfigDict(frozen=True)

    pin_id: str
    group_id: GroupId
    dataset_id: DatasetId
    source_type: str
    title: str
    summary: str
    start_ts_ms: int
    end_ts_ms: int
    anchor_msg_id: MsgId | None = None
    msg_ids: tuple[MsgId, ...] = ()
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at_ms: int
    # Imports the dataset has selected without any change since this pin was made. Set by storage;
    # None when the selection changed or was never recorded.
    scope_import_ids: tuple[ImportId, ...] | None = None

    @property
    def quoted_msg_ids(self) -> tuple[MsgId, ...]:
        """Messages a report excerpts from this pin, in display order (at most four)."""
        return self.msg_ids[:4] or ((self.anchor_msg_id,) if self.anchor_msg_id else ())
