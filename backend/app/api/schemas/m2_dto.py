"""Pydantic DTOs for M2.1 lexicon governance, memory archaeology, and pinned highlights."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.api.schemas.dto import MemberDto, PresentedMessageDto
from app.domain.enums import LexiconAction, LexiconRuleType


class LexiconRuleDto(BaseModel):
    rule_id: str
    group_id: str
    rule_type: LexiconRuleType
    source_term: str
    target_terms: list[str] = Field(default_factory=list)
    canonical_term: str | None = None
    active: bool = True
    version_added: int
    created_at_ms: int


class LexiconHistoryDto(BaseModel):
    history_id: str
    group_id: str
    action: LexiconAction
    rule_id: str
    rule_type: LexiconRuleType
    source_term: str
    lexicon_version: int
    created_at_ms: int


class LexiconStateResponse(BaseModel):
    group_id: str
    lexicon_version: int
    rules: list[LexiconRuleDto]
    history: list[LexiconHistoryDto]


class LexiconRuleCreateRequest(BaseModel):
    rule_type: LexiconRuleType
    source_term: str
    target_terms: list[str] = Field(default_factory=list)
    canonical_term: str | None = None


class LexiconMutationResponse(BaseModel):
    group_id: str
    lexicon_version: int
    rebuilt_fts_token_docs: int
    invalidated_cache_entries: int
    rule: LexiconRuleDto | None = None
    undone_entry: LexiconHistoryDto | None = None
    rules: list[LexiconRuleDto]
    history: list[LexiconHistoryDto]


class MemoryPeakNodeDto(BaseModel):
    date: str
    count: int
    unique_speakers: int
    start_ts_ms: int
    end_ts_ms: int
    anchor_msg_id: str


class MemoryArchaeologyResponse(BaseModel):
    dataset_id: str
    query: str
    total_hits: int
    unique_speakers: int
    active_days: int
    first_observed_msg_id: str | None = None
    first_observed_ts_ms: int | None = None
    first_observed_member_key: str | None = None
    first_distinct_follower_msg_id: str | None = None
    first_distinct_follower_ts_ms: int | None = None
    first_distinct_follower_member_key: str | None = None
    last_observed_msg_id: str | None = None
    last_observed_ts_ms: int | None = None
    daily_curve: list[dict[str, Any]] = Field(default_factory=list)
    peaks: list[MemoryPeakNodeDto] = Field(default_factory=list)
    top_users: list[dict[str, Any]] = Field(default_factory=list)
    first_context: list[PresentedMessageDto] = Field(default_factory=list)
    first_context_target_index: int = 0
    members: dict[str, MemberDto] = Field(default_factory=dict)
    disclaimer: str


class PinHighlightCreateRequest(BaseModel):
    source_type: str = "memory_term"
    title: str
    summary: str = ""
    start_ts_ms: int
    end_ts_ms: int
    anchor_msg_id: str | None = None
    msg_ids: list[str] = Field(default_factory=list)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class PinHighlightDto(BaseModel):
    pin_id: str
    group_id: str
    dataset_id: str
    source_type: str
    title: str
    summary: str
    start_ts_ms: int
    end_ts_ms: int
    anchor_msg_id: str | None = None
    msg_ids: list[str] = Field(default_factory=list)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at_ms: int
