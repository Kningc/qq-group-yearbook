"""Group-scoped lexicon governance service (pure governance layer; zero SQLite/API imports)."""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.domain.entities import LexiconHistoryEntry, LexiconRule
from app.domain.enums import LexiconRuleType
from app.domain.errors import DomainError
from app.domain.ids import GroupId
from app.domain.ports import LexiconRepository


@dataclass(frozen=True)
class LexiconMutationResult:
    """Outcome of a lexicon add/remove/undo operation."""

    lexicon_version: int
    rule: LexiconRule | None = None
    undone_entry: LexiconHistoryEntry | None = None


def _normalize_term(raw: str) -> str:
    return raw.strip().lower()


class LexiconGovernanceService:
    """Validates and applies group-scoped merge/split/alias/exclude rules with undo support."""

    def __init__(self, repo: LexiconRepository) -> None:
        self._repo = repo

    def list_rules(self, group_id: GroupId) -> list[LexiconRule]:
        return self._repo.list_rules(group_id, active_only=True)

    def list_history(self, group_id: GroupId, *, limit: int = 50) -> list[LexiconHistoryEntry]:
        return self._repo.list_history(group_id, limit=limit)

    def add_rule(
        self,
        group_id: GroupId,
        *,
        rule_type: LexiconRuleType,
        source_term: str,
        target_terms: list[str] | None = None,
        canonical_term: str | None = None,
        next_version: int,
    ) -> LexiconRule:
        src = _normalize_term(source_term)
        if not src:
            raise DomainError("词库规则 source_term 不能为空")

        norm_parts: tuple[str, ...] = ()
        norm_canon: str | None = None

        if rule_type == LexiconRuleType.MERGE:
            if len(src) < 2:
                raise DomainError("合词规则至少需要 2 个字符")
        elif rule_type == LexiconRuleType.SPLIT:
            parts = tuple(_normalize_term(p) for p in (target_terms or []) if _normalize_term(p))
            if len(parts) < 2:
                raise DomainError("拆词规则至少需要 2 个子词")
            norm_parts = parts
        elif rule_type == LexiconRuleType.ALIAS:
            canon = _normalize_term(canonical_term or "")
            if not canon or canon == src:
                raise DomainError("归并规则必须提供不同于原词的目标词 canonical_term")
            norm_canon = canon
        elif rule_type == LexiconRuleType.EXCLUDE:
            pass

        now_ms = int(time.time() * 1000)
        return self._repo.add_rule(
            group_id,
            rule_type,
            src,
            target_terms=norm_parts,
            canonical_term=norm_canon,
            lexicon_version=next_version,
            now_ms=now_ms,
        )

    def remove_rule(
        self,
        group_id: GroupId,
        rule_id: str,
        *,
        next_version: int,
    ) -> LexiconRule | None:
        now_ms = int(time.time() * 1000)
        return self._repo.remove_rule(
            group_id,
            rule_id,
            lexicon_version=next_version,
            now_ms=now_ms,
        )

    def undo_last(
        self,
        group_id: GroupId,
        *,
        next_version: int,
    ) -> LexiconHistoryEntry | None:
        now_ms = int(time.time() * 1000)
        return self._repo.undo_last(
            group_id,
            lexicon_version=next_version,
            now_ms=now_ms,
        )
