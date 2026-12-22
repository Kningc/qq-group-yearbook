"""Service-layer read/write presentation DTOs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.domain.entities import Dataset, Group, ImportCounts, ImportRecord, JobRecord
from app.domain.ids import MemberKey, SafeDisplayName


@dataclass(frozen=True)
class ImportExecutionResult:
    group: Group
    import_record: ImportRecord
    dataset: Dataset
    job: JobRecord
    counts: ImportCounts


@dataclass(frozen=True)
class PresentedMember:
    member_key: MemberKey
    display_name: SafeDisplayName
    latest_title: str | None
    is_bot_candidate: bool
    is_bot_confirmed: bool
    hide_in_share: bool
    bot_signals: tuple[str, ...]
    latest_group_card: str | None = None
    latest_nickname: str | None = None
    custom_display_name: str | None = None
    bot_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class PresentedMessage:
    msg_id: str
    ts_ms: int
    seq_raw: str
    member_key: MemberKey
    sender_display_name: SafeDisplayName
    rendered_text: str
    clean_text: str
    is_valid: bool
    is_system: bool
    is_recalled: bool
    reply_to_msg_id: str | None = None
    element_types: tuple[str, ...] = ()


@dataclass(frozen=True)
class DatasetSummary:
    dataset: Dataset
    counts: ImportCounts
    interaction_counts: dict[str, int]
    members: list[PresentedMember]


@dataclass(frozen=True)
class SourceBrowseEntry:
    name: str
    path: str
    kind: Literal["export", "folder", "json"]


@dataclass(frozen=True)
class SourceBrowseResult:
    """One local folder as the export picker shows it; names only, never contents."""

    path: str
    parent: str | None
    is_export: bool
    entries: list[SourceBrowseEntry]
    truncated: bool
    shortcuts: list[tuple[str, str]]
