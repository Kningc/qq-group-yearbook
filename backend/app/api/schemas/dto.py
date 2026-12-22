"""Pydantic request/response DTOs for the core API endpoints (single OpenAPI contract source)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    ComputeStatus,
    DisplayMode,
    ExportTimeSource,
    ImportStatus,
    SourceType,
    TimeConfidence,
)


class HealthResponse(BaseModel):
    status: str = "ok"
    ai_enabled: bool = False
    host_binding: str = "127.0.0.1"


class ImportProbeRequest(BaseModel):
    source_path: str
    user_confirmed_export_time_ms: int | None = None


class ExportTimeDto(BaseModel):
    export_time_ms: int | None = None
    source: ExportTimeSource
    confidence: TimeConfidence


class ImportProbeResponse(BaseModel):
    source_type: SourceType
    source_label: str
    peer_uid: str
    group_name: str
    manifest_hash: str
    export_time: ExportTimeDto
    declared_total_messages: int | None = None
    chunk_count: int


class SourceBrowseEntryDto(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    path: str
    kind: Literal["export", "folder", "json"]


class SourceShortcutDto(BaseModel):
    label: str
    path: str


class SourceBrowseResponse(BaseModel):
    path: str
    parent: str | None = None
    is_export: bool
    entries: list[SourceBrowseEntryDto]
    truncated: bool = False
    shortcuts: list[SourceShortcutDto]


class ImportCreateRequest(BaseModel):
    source_path: str
    user_confirmed_export_time_ms: int | None = Field(default=None, ge=0)
    override_declared: bool = False
    allow_duplicate: bool = False
    dataset_name: str | None = None


class ImportCountsDto(BaseModel):
    input_record_count: int
    parsed_record_count: int
    malformed_record_count: int
    duplicate_record_count: int
    unique_message_count: int
    valid_message_count: int
    text_elem_message_count: int
    markdown_elem_message_count: int
    analyzable_text_message_count: int


class GroupDto(BaseModel):
    group_id: str
    peer_uid: str
    group_name: str
    timezone: str
    lexicon_version: int
    bot_roster_version: int
    identity_version: int
    created_at_ms: int


class ImportRecordDto(BaseModel):
    import_id: str
    group_id: str
    source_type: SourceType
    source_label: str
    export_time_ms: int | None = None
    export_time_source: ExportTimeSource
    export_time_confidence: TimeConfidence
    manifest_hash: str
    input_record_count: int
    parsed_record_count: int
    duplicate_record_count: int
    status: ImportStatus
    imported_at_ms: int
    observed_group_name: str | None = None
    original_export_time_ms: int | None = None
    original_export_time_source: ExportTimeSource | None = None
    original_export_time_confidence: TimeConfidence | None = None
    export_time_confirmed_at_ms: int | None = None


class DatasetDto(BaseModel):
    dataset_id: str
    group_id: str
    name: str
    import_ids: list[str]
    start_ts_ms: int | None = None
    end_ts_ms: int | None = None
    created_at_ms: int


class JobDto(BaseModel):
    job_id: str
    job_type: str
    target_id: str | None = None
    status: ComputeStatus
    progress: float
    checkpoint_json: dict[str, Any] = Field(default_factory=dict)
    error_detail: str | None = None
    created_at_ms: int
    updated_at_ms: int


class ImportCreateResponse(BaseModel):
    group: GroupDto
    import_record: ImportRecordDto
    dataset: DatasetDto
    job: JobDto
    counts: ImportCountsDto


class DeleteImportResponse(BaseModel):
    deleted: bool
    import_id: str


class DatasetCreateRequest(BaseModel):
    group_id: str
    name: str
    import_ids: list[str]
    start_ts_ms: int | None = None
    end_ts_ms: int | None = None


class MemberDto(BaseModel):
    member_key: str
    display_name: str
    latest_group_card: str | None = None
    latest_nickname: str | None = None
    custom_display_name: str | None = None
    latest_title: str | None = None
    is_bot_candidate: bool
    is_bot_confirmed: bool
    hide_in_share: bool
    bot_signals: list[str] = Field(default_factory=list)
    bot_reasons: list[str] = Field(default_factory=list)


class DatasetSummaryResponse(BaseModel):
    dataset: DatasetDto
    counts: ImportCountsDto
    interaction_counts: dict[str, int]
    members: list[MemberDto]


class PresentedMessageDto(BaseModel):
    msg_id: str
    ts_ms: int
    seq_raw: str
    member_key: str
    sender_display_name: str
    rendered_text: str
    clean_text: str
    is_valid: bool
    is_system: bool
    is_recalled: bool
    reply_to_msg_id: str | None = None
    element_types: list[str] = Field(default_factory=list)


class DatasetMessagesResponse(BaseModel):
    dataset_id: str
    mode: DisplayMode
    items: list[PresentedMessageDto]


class MemberGovernancePatchRequest(BaseModel):
    custom_display_name: str | None = None
    clear_custom_display_name: bool = False
    hide_in_share: bool | None = None
    is_bot_confirmed: bool | None = None
