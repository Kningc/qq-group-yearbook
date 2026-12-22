"""Loads one dataset's local material for the AI layer and builds verification contexts."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.ai.pseudonymizer import MAX_LINE_CHARS, Pseudonymizer
from app.ai.tokens import estimate_tokens
from app.ai.verifier import VerifyContext
from app.composite.events import DetectedEvent
from app.composite.highlights import HighlightCandidate
from app.domain.ai_stats import StatValue, build_stat_table, person_message_counts
from app.domain.entities import CanonicalMessage, Dataset, Group, MemberProfile
from app.domain.enums import ComputeStatus, InteractionScope
from app.domain.errors import NotFoundError
from app.domain.ids import DatasetId, MemberKey, MsgId
from app.measure.context import MeasureFilter, resolve_timezone
from app.recap.freezer import SNAPSHOT_METRIC_IDS
from app.services.events_media_service import EventsMediaService
from app.services.workbench_service import WorkbenchService, clamp_dataset_window
from app.storage.repos.ai_artifacts import SqliteVlmCaptionRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository

LINE_PREFIX_TOKENS = 14  # "[m0001 03-12 21:05] P01："


@dataclass(frozen=True)
class AiScope:
    """The user's current filter for a task; it never widens the dataset itself."""

    start_ts_ms: int | None = None
    end_ts_ms: int | None = None
    timezone: str | None = None
    interaction_scope: InteractionScope = InteractionScope.ALL
    use_captions: bool = False

    def measure_filter(self, timezone: str) -> MeasureFilter:
        return MeasureFilter(
            start_ts_ms=self.start_ts_ms,
            end_ts_ms=self.end_ts_ms,
            interaction_scope=self.interaction_scope,
            timezone=self.timezone or timezone,
        )

    @classmethod
    def from_record(cls, scope: Mapping[str, Any]) -> AiScope:
        """Restore the scope a stored task or draft was made for."""
        return cls(
            start_ts_ms=scope.get("start_ts_ms"),
            end_ts_ms=scope.get("end_ts_ms"),
            timezone=scope.get("timezone"),
            interaction_scope=InteractionScope(scope.get("interaction_scope") or "all"),
        )


@dataclass
class AiMaterial:
    dataset: Dataset
    group: Group
    tz: ZoneInfo
    messages: list[CanonicalMessage]
    members: list[MemberProfile]
    pseudo: Pseudonymizer
    authors: dict[MsgId, MemberKey]
    captions: dict[str, str]
    events: list[DetectedEvent] = field(default_factory=list)
    highlights: list[HighlightCandidate] = field(default_factory=list)

    def line(self, message: CanonicalMessage) -> str:
        """Canonical text of one message as it will be sent, capped in length."""
        text = self.pseudo.message_text(message, self.authors, self.captions) or "[空消息]"
        # One message is one line: a line break in chat text could forge another message.
        text = " ".join(text.split())
        if len(text) <= MAX_LINE_CHARS:
            return text
        cut = text[:MAX_LINE_CHARS]
        if cut.rfind("{{") > cut.rfind("}}"):  # never leave half a placeholder behind
            cut = cut[: cut.rfind("{{")]
        return f"{cut}…（过长，后文省略）"

    def costs(self) -> list[int]:
        return [
            estimate_tokens(self.pseudo.outbound(self.line(m))) + LINE_PREFIX_TOKENS
            for m in self.messages
        ]

    def transcript(self, indexes: Sequence[int], aliases: Mapping[str, str]) -> str:
        """Render consecutive messages with task-local ids, scanning each before it leaves."""
        out: list[str] = []
        for i in indexes:
            m = self.messages[i]
            text = self.line(m)
            self.pseudo.assert_safe(text)
            when = datetime.fromtimestamp(m.ts_ms / 1000, tz=self.tz).strftime("%m-%d %H:%M")
            who = self.pseudo.codes.get(str(m.member_key), "未知成员")
            out.append(f"[{aliases[str(m.msg_id)]} {when}] {who}：{self.pseudo.outbound(text)}")
        return "\n".join(out)


def alias_table(msg_ids: Sequence[str]) -> dict[str, str]:
    """`{msg_id: m0001}` in the given order."""
    return {msg_id: f"m{i:04d}" for i, msg_id in enumerate(msg_ids, start=1)}


class AiMaterialLoader:
    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        dataset_repo: SqliteDatasetRepository,
        vlm_repo: SqliteVlmCaptionRepository,
        workbench: WorkbenchService,
        events: EventsMediaService,
    ) -> None:
        self._group_repo = group_repo
        self._dataset_repo = dataset_repo
        self._vlm_repo = vlm_repo
        self._workbench = workbench
        self._events = events

    def dataset_and_group(self, dataset_id: str) -> tuple[Dataset, Group]:
        ds = self._dataset_repo.get_dataset(DatasetId(dataset_id))
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group(ds.group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")
        return ds, group

    def fingerprint(self, dataset_id: str, *, use_captions: bool) -> str:
        """Changes whenever anything behind a not yet sent request changes."""
        ds, group = self.dataset_and_group(dataset_id)
        parts = {
            "dataset": str(ds.dataset_id),
            "imports": sorted(str(i) for i in ds.import_ids),
            "window": [ds.start_ts_ms, ds.end_ts_ms],
            "lexicon": group.lexicon_version,
            "bots": group.bot_roster_version,
            "identity": group.identity_version,
            "vlm": self._vlm_repo.cache_version(str(ds.group_id)) if use_captions else None,
        }
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:24]

    def vlm_version(self, group_id: str) -> int:
        return self._vlm_repo.cache_version(group_id)

    def load(self, dataset_id: str, scope: AiScope) -> AiMaterial:
        ds, group = self.dataset_and_group(dataset_id)
        replay = self._events.load_replay_material(
            ds.dataset_id,
            start_ts_ms=scope.start_ts_ms,
            end_ts_ms=scope.end_ts_ms,
            timezone=scope.timezone,
            interaction_scope=scope.interaction_scope,
        )
        captions = (
            {c.md5: c.caption for c in reversed(self._vlm_repo.list_captions(str(ds.group_id)))}
            if scope.use_captions
            else {}
        )
        return AiMaterial(
            dataset=ds,
            group=group,
            tz=resolve_timezone(scope.timezone or group.timezone),
            messages=replay.messages,
            members=replay.members,
            pseudo=Pseudonymizer(replay.members),
            authors={m.msg_id: m.member_key for m in replay.messages},
            captions=captions,
            events=replay.events,
            highlights=replay.highlights,
        )

    def members(self, dataset_id: str) -> list[MemberProfile]:
        return self._dataset_repo.open_view(DatasetId(dataset_id)).list_members()

    def scope_record(self, dataset_id: str, scope: AiScope) -> dict[str, Any]:
        """What a task really covers: the dataset narrowed by the requested window."""
        ds, group = self.dataset_and_group(dataset_id)
        clamped = clamp_dataset_window(ds, scope.measure_filter(group.timezone))
        return {
            "import_ids": [str(i) for i in ds.import_ids],
            "start_ts_ms": clamped.start_ts_ms,
            "end_ts_ms": clamped.end_ts_ms,
            "timezone": scope.timezone,
            "interaction_scope": scope.interaction_scope.value,
            "use_captions": scope.use_captions,
        }

    def metrics(
        self, dataset_id: str, scope: AiScope, *, metric_ids: Sequence[str] = ()
    ) -> dict[str, Any]:
        """Class-A metrics of exactly this scope, in the shape a report snapshot stores."""
        _ds, group = self.dataset_and_group(dataset_id)
        evaluated, _members = self._workbench.evaluate_metrics(
            DatasetId(dataset_id),
            metric_ids=list(metric_ids or SNAPSHOT_METRIC_IDS),
            filters=scope.measure_filter(group.timezone),
            include_local_assets=False,
        )
        return {
            mid: {"data": ev.result.data}
            for mid, ev in evaluated.items()
            if ev.compute_status == ComputeStatus.SUCCEEDED
        }

    def stats(self, dataset_id: str, scope: AiScope) -> dict[str, StatValue]:
        return build_stat_table(self.metrics(dataset_id, scope))

    def person_counts(self, dataset_id: str, scope: AiScope) -> dict[str, int]:
        return person_message_counts(
            self.metrics(dataset_id, scope, metric_ids=("person.profiles",))
        )

    def verify_context(
        self,
        dataset_id: str,
        *,
        authorized: Collection[str],
        stat_keys: Collection[str],
        scope: AiScope,
    ) -> VerifyContext:
        """Compare against the dataset as it is now, limited to what the task could read."""
        ds, group = self.dataset_and_group(dataset_id)
        view = self._dataset_repo.open_view_for_dataset(ds)
        members = view.list_members()
        pseudo = Pseudonymizer(members)
        tz = resolve_timezone(scope.timezone or group.timezone)
        allowed = frozenset(authorized)
        authors: dict[MsgId, MemberKey] = {}
        wanted: list[CanonicalMessage] = []
        if allowed:
            for m in view.iter_messages():
                authors[m.msg_id] = m.member_key
                if m.is_valid and str(m.msg_id) in allowed:
                    wanted.append(m)

        def all_texts() -> list[str]:
            messages = list(view.iter_messages())
            speakers = {m.msg_id: m.member_key for m in messages}
            return [pseudo.message_text(m, speakers) for m in messages if m.is_valid]

        return VerifyContext(
            all_texts=all_texts,
            texts={str(m.msg_id): pseudo.message_text(m, authors) for m in wanted},
            authors={str(m.msg_id): str(m.member_key) for m in wanted},
            labels={
                str(m.msg_id): datetime.fromtimestamp(m.ts_ms / 1000, tz=tz).strftime(
                    "%Y-%m-%d %H:%M"
                )
                for m in wanted
            },
            authorized=allowed,
            stat_keys=frozenset(stat_keys),
            person_counts=self.person_counts(dataset_id, scope),
            member_keys=frozenset(str(m.member_key) for m in members),
            account_tokens=pseudo.accounts,
        )
