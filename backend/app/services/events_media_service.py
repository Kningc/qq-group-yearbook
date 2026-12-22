"""Application service for M2.3 event replay, propagation timelines, highlights, & safe assets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.composite.events import DetectedEvent, EventOverrideInput, detect_replay_events
from app.composite.highlights import HighlightCandidate, build_highlight_candidates
from app.composite.timelines import compute_propagation_timelines
from app.domain.entities import CanonicalMessage, MemberProfile
from app.domain.enums import AvailabilityStatus, DisplayMode, InteractionScope
from app.domain.errors import DomainError, NotFoundError, PathTraversalError
from app.domain.ids import DatasetId, GroupId
from app.governance.identity import IdentityPresenter
from app.measure.context import MeasureFilter
from app.nlp.lexicon_rules import compile_lexicon_rules
from app.nlp.tokenizer import tokenize_for_analysis
from app.services.dataset_presenter import present_member, present_messages
from app.services.models import PresentedMember, PresentedMessage
from app.services.workbench_service import clamp_dataset_window
from app.storage.repos.assets import SqliteAssetRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.event_overrides import SqliteEventOverrideRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.lexicon import SqliteLexiconRepository
from app.storage.repos.pins import SqlitePinRepository
from app.storage.thumbnail_cache import (
    BoundedThumbnailCache,
    ThumbnailArtifact,
    validate_safe_md5,
)


@dataclass(frozen=True)
class PresentedEventReplay:
    dataset_id: str
    availability: AvailabilityStatus
    diagnostic_reason: str | None
    events: list[DetectedEvent]
    core_messages_by_id: dict[str, PresentedMessage]
    members: dict[str, PresentedMember]


@dataclass(frozen=True)
class PresentedTimelines:
    dataset_id: str
    data: dict[str, Any]
    members: dict[str, PresentedMember]


@dataclass(frozen=True)
class PresentedHighlightPool:
    dataset_id: str
    availability: AvailabilityStatus
    diagnostic_reason: str | None
    candidates: list[HighlightCandidate]
    pinned_keys: set[str]
    members: dict[str, PresentedMember]


@dataclass(frozen=True)
class ReplayMaterial:
    """One tokenization pass shared by event replay, highlights, and the M5 packer."""

    messages: list[CanonicalMessage]
    events: list[DetectedEvent]
    highlights: list[HighlightCandidate]
    members: list[MemberProfile]


class EventsMediaService:
    """Orchestrates M2.3 composite insights and safe local thumbnail delivery (Class-C)."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        dataset_repo: SqliteDatasetRepository,
        lexicon_repo: SqliteLexiconRepository,
        pin_repo: SqlitePinRepository,
        override_repo: SqliteEventOverrideRepository,
        asset_repo: SqliteAssetRepository,
        thumbnail_cache: BoundedThumbnailCache,
    ) -> None:
        self._group_repo = group_repo
        self._dataset_repo = dataset_repo
        self._lexicon_repo = lexicon_repo
        self._pin_repo = pin_repo
        self._override_repo = override_repo
        self._asset_repo = asset_repo
        self._thumbnail_cache = thumbnail_cache

    def _load_scoped_messages(
        self,
        dataset_id: DatasetId,
        *,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
    ) -> tuple[Any, Any, list[Any], list[list[str]], list[Any], str]:
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group(ds.group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")

        eff_tz = timezone or group.timezone
        eff_filter = MeasureFilter(
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            interaction_scope=interaction_scope,
            timezone=eff_tz,
        )
        clamped = clamp_dataset_window(ds, eff_filter)
        view = self._dataset_repo.open_view_for_dataset(clamped)
        members = view.list_members()
        confirmed_bots = {m.member_key for m in members if m.is_bot_confirmed}

        valid_msgs = [m for m in view.iter_messages() if m.is_valid]
        if interaction_scope == InteractionScope.HUMAN_ONLY and confirmed_bots:
            valid_msgs = [m for m in valid_msgs if m.member_key not in confirmed_bots]

        compiled = compile_lexicon_rules(
            self._lexicon_repo.list_rules(ds.group_id, active_only=True)
        )
        tokens_per_msg = [
            tokenize_for_analysis(m.clean_text, compiled) if m.has_analyzable_text else []
            for m in valid_msgs
        ]
        return ds, view, valid_msgs, tokens_per_msg, members, eff_tz

    def get_events(
        self,
        dataset_id: DatasetId,
        *,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedEventReplay:
        _ds, view, valid_msgs, tokens_per_msg, members, eff_tz = self._load_scoped_messages(
            dataset_id,
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            timezone=timezone,
            interaction_scope=interaction_scope,
        )
        stored_overrides = self._override_repo.list_overrides(dataset_id)
        ov_inputs = [
            EventOverrideInput(action=o.action, target_key=o.target_key, payload=o.payload)
            for o in stored_overrides
        ]
        replay = detect_replay_events(
            valid_msgs, tokens_per_msg, overrides=ov_inputs, timezone=eff_tz
        )

        msg_by_id = {str(m.msg_id): m for m in valid_msgs}
        needed_ids: list[str] = []
        seen: set[str] = set()
        for ev in replay.events:
            for mid in (*ev.core_msg_ids, *ev.uncertain_msg_ids[:4]):
                if mid not in seen and mid in msg_by_id:
                    seen.add(mid)
                    needed_ids.append(mid)
        presented_list = present_messages(
            view, [msg_by_id[mid] for mid in needed_ids], members=members, mode=mode
        )
        core_map = {m.msg_id: m for m in presented_list}

        presenter = IdentityPresenter(members)
        member_map = {str(m.member_key): present_member(m, presenter, mode) for m in members}
        return PresentedEventReplay(
            dataset_id=str(dataset_id),
            availability=replay.availability,
            diagnostic_reason=replay.diagnostic_reason,
            events=replay.events,
            core_messages_by_id=core_map,
            members=member_map,
        )

    def load_replay_material(
        self,
        dataset_id: DatasetId,
        *,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        highlight_limit: int = 200,
    ) -> ReplayMaterial:
        """Messages in scope with their edited events and a long highlight ranking."""
        _ds, _view, valid_msgs, tokens, members, eff_tz = self._load_scoped_messages(
            dataset_id,
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            timezone=timezone,
            interaction_scope=interaction_scope,
        )
        overrides = [
            EventOverrideInput(action=o.action, target_key=o.target_key, payload=o.payload)
            for o in self._override_repo.list_overrides(dataset_id)
        ]
        replay = detect_replay_events(valid_msgs, tokens, overrides=overrides, timezone=eff_tz)
        _status, highlights, _reason = build_highlight_candidates(
            valid_msgs, tokens, top_k=highlight_limit
        )
        return ReplayMaterial(valid_msgs, replay.events, highlights, members)

    def apply_event_override(
        self,
        dataset_id: DatasetId,
        *,
        action: str,
        target_key: str,
        payload: dict[str, Any],
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedEventReplay:
        if self._dataset_repo.get_dataset(dataset_id) is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        self._validate_event_override(
            dataset_id,
            action=action,
            target_key=target_key,
            payload=payload,
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            timezone=timezone,
            interaction_scope=interaction_scope,
        )
        self._override_repo.add_override(
            dataset_id, action=action, target_key=target_key, payload=payload
        )
        return self.get_events(
            dataset_id,
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            timezone=timezone,
            interaction_scope=interaction_scope,
            mode=mode,
        )

    def _validate_event_override(
        self,
        dataset_id: DatasetId,
        *,
        action: str,
        target_key: str,
        payload: dict[str, Any],
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
    ) -> None:
        if action not in {"rename", "split", "merge", "exclude_relay"}:
            raise DomainError(f"Unsupported event override action: {action}")
        if not target_key.strip():
            raise DomainError("target_key must not be empty")
        if action == "exclude_relay":
            return

        current = self.get_events(
            dataset_id,
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            timezone=timezone,
            interaction_scope=interaction_scope,
        )
        events_by_id = {e.event_id: e for e in current.events}
        target = events_by_id.get(target_key)
        if target is None:
            raise DomainError(f"Target event not found: {target_key}")

        if action == "rename":
            title = payload.get("title")
            if not isinstance(title, str) or not title.strip():
                raise DomainError("rename requires a non-empty string title")
        elif action == "split":
            raw_mid = payload.get("split_msg_id")
            raw_ts = payload.get("split_ts_ms")
            if raw_mid is not None:
                if not isinstance(raw_mid, str) or not raw_mid.strip():
                    raise DomainError("split_msg_id must be a non-empty string")
                mid = raw_mid.strip()
                if mid not in target.all_msg_ids or target.all_msg_ids[0] == mid:
                    raise DomainError(
                        "split_msg_id must reference a non-first message inside target event"
                    )
            elif raw_ts is not None:
                if isinstance(raw_ts, bool) or not isinstance(raw_ts, int):
                    raise DomainError("split_ts_ms must be an integer millisecond timestamp")
                if not (target.start_ts_ms < raw_ts <= target.end_ts_ms):
                    raise DomainError("split_ts_ms must fall strictly inside the event span")
            else:
                raise DomainError("split requires either split_msg_id or integer split_ts_ms")
        elif action == "merge":
            other_id = payload.get("other_event_id")
            if not isinstance(other_id, str) or not other_id.strip():
                raise DomainError("merge requires other_event_id")
            if other_id == target_key or other_id not in events_by_id:
                raise DomainError(f"Invalid other_event_id for merge: {other_id}")

    def get_timelines(
        self,
        dataset_id: DatasetId,
        *,
        kind: str = "all",
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedTimelines:
        _ds, _view, valid_msgs, tokens_per_msg, members, eff_tz = self._load_scoped_messages(
            dataset_id,
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            timezone=timezone,
            interaction_scope=interaction_scope,
        )
        data = compute_propagation_timelines(valid_msgs, tokens_per_msg, kind=kind, timezone=eff_tz)
        presenter = IdentityPresenter(members)
        member_map = {str(m.member_key): present_member(m, presenter, mode) for m in members}
        return PresentedTimelines(dataset_id=str(dataset_id), data=data, members=member_map)

    def get_highlight_candidates(
        self,
        dataset_id: DatasetId,
        *,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedHighlightPool:
        _ds, _view, valid_msgs, tokens_per_msg, members, _eff_tz = self._load_scoped_messages(
            dataset_id,
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            timezone=timezone,
            interaction_scope=interaction_scope,
        )
        avail, cands, reason = build_highlight_candidates(valid_msgs, tokens_per_msg)
        pins = self._pin_repo.list_pins(dataset_id)
        pinned_keys = {
            str(p.metadata_json.get("candidate_id") or p.anchor_msg_id or "") for p in pins
        }
        presenter = IdentityPresenter(members)
        member_map = {str(m.member_key): present_member(m, presenter, mode) for m in members}
        return PresentedHighlightPool(
            dataset_id=str(dataset_id),
            availability=avail,
            diagnostic_reason=reason,
            candidates=cands,
            pinned_keys=pinned_keys,
            members=member_map,
        )

    def get_safe_asset_thumbnail(
        self,
        group_id: GroupId,
        md5: str,
        *,
        max_px: int = 320,
    ) -> ThumbnailArtifact | None:
        """Strictly validate MD5, resolve via realpath + same-MD5 backfill, serve via LRU cache."""
        try:
            safe_md5 = validate_safe_md5(md5)
        except ValueError as exc:
            raise PathTraversalError(f"Rejected unsafe asset identifier: {md5}") from exc

        if self._group_repo.get_group(group_id) is None:
            raise NotFoundError(f"Group not found: {group_id}")

        local_path = self._asset_repo.resolve_local_path(group_id, safe_md5)
        if local_path is None:
            return None
        return self._thumbnail_cache.get_or_create(
            group_id=str(group_id),
            md5=safe_md5,
            source_path=local_path,
            max_px=max_px,
        )

    def clear_thumbnail_cache(self) -> tuple[int, int]:
        return self._thumbnail_cache.clear()
