"""Pydantic DTOs for M2.3 event replay, propagation timelines, highlight pool, & asset cache."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.api.schemas.dto import MemberDto, PresentedMessageDto
from app.domain.enums import AvailabilityStatus


class EventDto(BaseModel):
    event_id: str
    title: str
    start_ts_ms: int
    end_ts_ms: int
    message_count: int
    unique_speakers: int
    peak_z_score: float
    max_reply_depth: int
    parallel_thread_count: int
    top_terms: list[str] = Field(default_factory=list)
    threads: list[dict[str, Any]] = Field(default_factory=list)
    relay_edges: list[dict[str, Any]] = Field(default_factory=list)
    uncertain_msg_ids: list[str] = Field(default_factory=list)
    core_msg_ids: list[str] = Field(default_factory=list)
    is_user_edited: bool = False


class EventReplayResponse(BaseModel):
    dataset_id: str
    availability: AvailabilityStatus
    diagnostic_reason: str | None = None
    events: list[EventDto] = Field(default_factory=list)
    core_messages_by_id: dict[str, PresentedMessageDto] = Field(default_factory=dict)
    members: dict[str, MemberDto] = Field(default_factory=dict)


class EventOverrideRequest(BaseModel):
    action: Literal["rename", "split", "merge", "exclude_relay"]
    target_key: str
    payload: dict[str, Any] = Field(default_factory=dict)


class TimelinesResponse(BaseModel):
    dataset_id: str
    disclaimer: str
    memes: list[dict[str, Any]] = Field(default_factory=list)
    topics: list[dict[str, Any]] = Field(default_factory=list)
    stickers: list[dict[str, Any]] = Field(default_factory=list)
    single_user_spam_excluded: dict[str, int] = Field(default_factory=dict)
    members: dict[str, MemberDto] = Field(default_factory=dict)


class HighlightCandidateDto(BaseModel):
    candidate_id: str
    title: str
    score: float
    start_ts_ms: int
    end_ts_ms: int
    message_count: int
    unique_users: int
    max_reply_depth: int
    max_repeat_chain: int
    sticker_count: int
    trigger_reasons: list[str] = Field(default_factory=list)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    anchor_msg_id: str
    sample_msg_ids: list[str] = Field(default_factory=list)
    participants: list[str] = Field(default_factory=list)
    is_pinned: bool = False


class HighlightCandidatesResponse(BaseModel):
    dataset_id: str
    availability: AvailabilityStatus
    diagnostic_reason: str | None = None
    candidates: list[HighlightCandidateDto] = Field(default_factory=list)
    members: dict[str, MemberDto] = Field(default_factory=dict)


class ThumbnailCacheClearResponse(BaseModel):
    removed_files: int
    freed_bytes: int
