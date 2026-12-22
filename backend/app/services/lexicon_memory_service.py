"""Application service for M2.1 group lexicon governance, memory archaeology, and pins."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

from app.composite.memory_search import MemoryArchaeologyResult, build_memory_archaeology
from app.domain.entities import LexiconHistoryEntry, LexiconRule, PinnedHighlight
from app.domain.enums import DisplayMode, InteractionScope, LexiconRuleType
from app.domain.errors import NotFoundError
from app.domain.ids import DatasetId, GroupId, MsgId
from app.governance.identity import IdentityPresenter
from app.governance.lexicon_service import LexiconGovernanceService
from app.measure.context import MeasureFilter
from app.nlp.lexicon_rules import compile_lexicon_rules
from app.nlp.tokenizer import build_search_tokens
from app.services.dataset_presenter import present_member, present_messages
from app.services.models import PresentedMember, PresentedMessage
from app.services.workbench_service import clamp_dataset_window
from app.storage.cache import SqliteMetricCache
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.lexicon import SqliteLexiconRepository
from app.storage.repos.pins import SqlitePinRepository
from app.storage.search import SearchFilter, SqliteSearchEngine


@dataclass(frozen=True)
class LexiconStateSnapshot:
    """Group lexicon version, active rules, and recent mutation history."""

    group_id: str
    lexicon_version: int
    rules: list[LexiconRule]
    history: list[LexiconHistoryEntry]


@dataclass(frozen=True)
class LexiconApplyResult:
    """Outcome of applying a lexicon mutation with exact incremental rebuild counts."""

    group_id: str
    lexicon_version: int
    rebuilt_fts_token_docs: int
    invalidated_cache_entries: int
    rule: LexiconRule | None
    undone_entry: LexiconHistoryEntry | None
    rules: list[LexiconRule]
    history: list[LexiconHistoryEntry]


@dataclass(frozen=True)
class PresentedMemoryArchaeology:
    """Privacy-safe group memory archaeology result with first-occurrence context & peaks."""

    dataset_id: str
    result: MemoryArchaeologyResult
    first_context: list[PresentedMessage]
    first_context_target_index: int
    members: dict[str, PresentedMember]


class LexiconMemoryService:
    """Coordinates lexicon rules, tokens-only FTS rebuild, L2/L3 cache invalidation, & memory."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        dataset_repo: SqliteDatasetRepository,
        lexicon_repo: SqliteLexiconRepository,
        pin_repo: SqlitePinRepository,
        search_engine: SqliteSearchEngine,
        metric_cache: SqliteMetricCache,
    ) -> None:
        self._group_repo = group_repo
        self._dataset_repo = dataset_repo
        self._lexicon_repo = lexicon_repo
        self._pin_repo = pin_repo
        self._search_engine = search_engine
        self._metric_cache = metric_cache
        self._gov = LexiconGovernanceService(lexicon_repo)

    def get_lexicon_state(self, group_id: GroupId) -> LexiconStateSnapshot:
        group = self._group_repo.get_group(group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {group_id}")
        return LexiconStateSnapshot(
            group_id=str(group_id),
            lexicon_version=group.lexicon_version,
            rules=self._gov.list_rules(group_id),
            history=self._gov.list_history(group_id),
        )

    def _finalize_lexicon_mutation(
        self,
        group_id: GroupId,
        *,
        rule: LexiconRule | None = None,
        undone_entry: LexiconHistoryEntry | None = None,
    ) -> LexiconApplyResult:
        self._group_repo.bump_version(group_id, "lexicon_version")
        updated_group = self._group_repo.get_group(group_id)
        assert updated_group is not None
        active_rules = self._gov.list_rules(group_id)
        compiled = compile_lexicon_rules(active_rules)

        # Exact rebuild: ONLY messages_fts_tokens (clean_text_norm / trigram untouched)
        rebuilt = self._lexicon_repo.rebuild_group_fts_tokens(
            group_id,
            lambda norm_text: build_search_tokens(norm_text, compiled),
        )
        # Exact invalidation: ONLY L2 & L3 caches (L1 basic stats & interactions untouched!)
        invalidated = self._metric_cache.invalidate_for_lexicon_change(group_id)
        return LexiconApplyResult(
            group_id=str(group_id),
            lexicon_version=updated_group.lexicon_version,
            rebuilt_fts_token_docs=rebuilt,
            invalidated_cache_entries=invalidated,
            rule=rule,
            undone_entry=undone_entry,
            rules=active_rules,
            history=self._gov.list_history(group_id),
        )

    def add_rule(
        self,
        group_id: GroupId,
        *,
        rule_type: LexiconRuleType,
        source_term: str,
        target_terms: list[str] | None = None,
        canonical_term: str | None = None,
    ) -> LexiconApplyResult:
        group = self._group_repo.get_group(group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {group_id}")
        saved = self._gov.add_rule(
            group_id,
            rule_type=rule_type,
            source_term=source_term,
            target_terms=target_terms,
            canonical_term=canonical_term,
            next_version=group.lexicon_version + 1,
        )
        return self._finalize_lexicon_mutation(group_id, rule=saved)

    def remove_rule(self, group_id: GroupId, rule_id: str) -> LexiconApplyResult:
        group = self._group_repo.get_group(group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {group_id}")
        removed = self._gov.remove_rule(
            group_id,
            rule_id,
            next_version=group.lexicon_version + 1,
        )
        if removed is None:
            raise NotFoundError(f"Lexicon rule not found: {rule_id}")
        return self._finalize_lexicon_mutation(group_id, rule=removed)

    def undo_last(self, group_id: GroupId) -> LexiconApplyResult:
        group = self._group_repo.get_group(group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {group_id}")
        undone = self._gov.undo_last(group_id, next_version=group.lexicon_version + 1)
        if undone is None:
            return LexiconApplyResult(
                group_id=str(group_id),
                lexicon_version=group.lexicon_version,
                rebuilt_fts_token_docs=0,
                invalidated_cache_entries=0,
                rule=None,
                undone_entry=None,
                rules=self._gov.list_rules(group_id),
                history=self._gov.list_history(group_id),
            )
        return self._finalize_lexicon_mutation(group_id, undone_entry=undone)

    def search_memory(
        self,
        dataset_id: DatasetId,
        *,
        query: str,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        start_ts_ms: int | None = None,
        end_ts_ms: int | None = None,
        timezone: str | None = None,
        context_before: int = 5,
        context_after: int = 5,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> PresentedMemoryArchaeology:
        """Locate first appearance context & historical peak nodes for a term/meme."""
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group(ds.group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")

        eff_filter = MeasureFilter(
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            interaction_scope=interaction_scope,
            timezone=timezone or group.timezone,
        )
        clamped = clamp_dataset_window(ds, eff_filter)
        view = self._dataset_repo.open_view_for_dataset(clamped)
        members = view.list_members()
        confirmed_bots = {m.member_key for m in members if m.is_bot_confirmed}

        # Pull ALL chronological hit metadata via Per-Term three-tier search (no 5000 cap)
        hits = self._search_engine.search_memory_hits(
            clamped,
            SearchFilter(
                query=query,
                interaction_scope=interaction_scope,
                start_ts_ms=start_ts_ms,
                end_ts_ms=end_ts_ms,
            ),
            confirmed_bots=confirmed_bots,
        )
        arch = build_memory_archaeology(
            query,
            hits,
            timezone=eff_filter.timezone,
        )

        first_ctx_items: list[PresentedMessage] = []
        target_idx = 0
        if arch.first_observed_msg_id is not None:
            ctx_win = self._search_engine.get_message_context(
                clamped,
                MsgId(arch.first_observed_msg_id),
                before=context_before,
                after=context_after,
            )
            if ctx_win is not None:
                first_ctx_items = present_messages(
                    view, ctx_win.messages, members=members, mode=mode
                )
                target_idx = ctx_win.target_index

        presenter = IdentityPresenter(members)
        member_map = {str(m.member_key): present_member(m, presenter, mode) for m in members}

        return PresentedMemoryArchaeology(
            dataset_id=str(dataset_id),
            result=arch,
            first_context=first_ctx_items,
            first_context_target_index=target_idx,
            members=member_map,
        )

    def list_pins(self, dataset_id: DatasetId) -> list[PinnedHighlight]:
        if self._dataset_repo.get_dataset(dataset_id) is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        return self._pin_repo.list_pins(dataset_id)

    def add_pin(
        self,
        dataset_id: DatasetId,
        *,
        source_type: str,
        title: str,
        summary: str,
        start_ts_ms: int,
        end_ts_ms: int,
        anchor_msg_id: str | None = None,
        msg_ids: list[str] | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> PinnedHighlight:
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        pin = PinnedHighlight(
            pin_id=f"pin_{uuid.uuid4().hex[:12]}",
            group_id=ds.group_id,
            dataset_id=dataset_id,
            source_type=source_type,
            title=title.strip() or "已钉选记忆",
            summary=summary.strip(),
            start_ts_ms=start_ts_ms,
            end_ts_ms=end_ts_ms,
            anchor_msg_id=MsgId(anchor_msg_id) if anchor_msg_id else None,
            msg_ids=tuple(MsgId(m) for m in (msg_ids or [])),
            metadata_json=metadata_json or {},
            created_at_ms=int(time.time() * 1000),
        )
        return self._pin_repo.add_pin(pin)

    def delete_pin(self, dataset_id: DatasetId, pin_id: str) -> bool:
        if self._dataset_repo.get_dataset(dataset_id) is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        deleted = self._pin_repo.delete_pin(dataset_id, pin_id)
        if not deleted:
            raise NotFoundError(f"Pinned item not found: {pin_id}")
        return True
