"""Loads one dataset's chat for the AI layer, masked, and the statistics that go with it."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from app.ai import transcript
from app.ai.pseudonymizer import MAX_LINE_CHARS, Pseudonymizer
from app.ai.tokens import estimate_tokens
from app.domain.ai_models import PrivacyRisk
from app.domain.entities import CanonicalMessage, Dataset, Group, MemberProfile
from app.domain.enums import ComputeStatus
from app.domain.errors import NotFoundError
from app.domain.ids import DatasetId, MemberKey, MsgId
from app.measure.context import MeasureFilter, resolve_timezone
from app.services.workbench_service import WorkbenchService
from app.storage.repos.ai_captions import SqliteVlmCaptionRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository

LINE_PREFIX_TOKENS = 12  # "[m0001 21:05] P01："


@dataclass(frozen=True)
class Excerpt:
    """Messages as they will be sent, and which ones they are."""

    text: str
    evidence: dict[str, str]
    risks: tuple[PrivacyRisk, ...]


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
    _lines: dict[int, str] = field(default_factory=dict)

    def line(self, i: int) -> str:
        """Canonical text of one message, capped in length. Masked once, then remembered."""
        if i not in self._lines:
            self._lines[i] = self._render(self.messages[i])
        return self._lines[i]

    def _render(self, message: CanonicalMessage) -> str:
        text = self.pseudo.message_text(message, self.authors, self.captions) or "[空消息]"
        # One message is one line: a line break in chat text could forge another message.
        flat = " ".join(text.split())
        if flat != text:
            # Numbers from several lines now stand side by side and may read as one.
            text = self.pseudo.scrub(flat)
        if len(text) <= MAX_LINE_CHARS:
            return text
        cut = text[:MAX_LINE_CHARS]
        if cut.rfind("{{") > cut.rfind("}}"):  # never leave half a placeholder behind
            cut = cut[: cut.rfind("{{")]
        return f"{self.pseudo.scrub(cut)}…（过长，后文省略）"

    def cost(self, i: int) -> int:
        return estimate_tokens(self.pseudo.outbound(self.line(i))) + LINE_PREFIX_TOKENS

    def excerpt(self, indexes: Sequence[int]) -> Excerpt:
        """Render messages with task-local ids, noting what masking left behind."""
        aliases = {i: f"m{n:04d}" for n, i in enumerate(indexes, start=1)}
        risks: list[PrivacyRisk] = []

        def row(i: int) -> tuple[int, str, str, str]:
            m = self.messages[i]
            text = self.line(i)
            risks.extend(self.pseudo.risks(text, aliases[i]))
            who = self.pseudo.codes.get(str(m.member_key), "未知成员")
            return m.ts_ms, aliases[i], who, self.pseudo.outbound(text)

        text = transcript.write(indexes, row, self.tz)
        return Excerpt(
            text, {a: str(self.messages[i].msg_id) for i, a in aliases.items()}, tuple(risks)
        )


class AiMaterialLoader:
    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        dataset_repo: SqliteDatasetRepository,
        vlm_repo: SqliteVlmCaptionRepository,
        workbench: WorkbenchService,
    ) -> None:
        self._group_repo = group_repo
        self._dataset_repo = dataset_repo
        self._vlm_repo = vlm_repo
        self._workbench = workbench

    def dataset_and_group(self, dataset_id: str) -> tuple[Dataset, Group]:
        ds = self._dataset_repo.get_dataset(DatasetId(dataset_id))
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group(ds.group_id)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")
        return ds, group

    def fingerprint(self, dataset_id: str) -> str:
        """Changes whenever anything behind a not yet sent request changes."""
        ds, group = self.dataset_and_group(dataset_id)
        parts = {
            "dataset": str(ds.dataset_id),
            "imports": sorted(str(i) for i in ds.import_ids),
            "window": [ds.start_ts_ms, ds.end_ts_ms],
            "bots": group.bot_roster_version,
            "identity": group.identity_version,
        }
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:24]

    def load(self, dataset_id: str) -> AiMaterial:
        ds, group = self.dataset_and_group(dataset_id)
        view = self._dataset_repo.open_view_for_dataset(ds)
        members = view.list_members()
        messages = [m for m in view.iter_messages() if m.is_valid]
        captions = self._vlm_repo.list_captions(str(ds.group_id))
        return AiMaterial(
            dataset=ds,
            group=group,
            tz=resolve_timezone(group.timezone),
            messages=messages,
            members=members,
            pseudo=Pseudonymizer(members),
            authors={m.msg_id: m.member_key for m in messages},
            captions={c.md5: c.caption for c in reversed(captions)},
        )

    def members(self, dataset_id: str) -> list[MemberProfile]:
        return self._dataset_repo.open_view(DatasetId(dataset_id)).list_members()

    def metrics(self, dataset_id: str, metric_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
        """`{metric_id: data}` over the whole dataset."""
        _ds, group = self.dataset_and_group(dataset_id)
        evaluated, _members = self._workbench.evaluate_metrics(
            DatasetId(dataset_id),
            metric_ids=list(metric_ids),
            filters=MeasureFilter(timezone=group.timezone),
            include_local_assets=False,
        )
        return {
            mid: ev.result.data or {}
            for mid, ev in evaluated.items()
            if ev.compute_status == ComputeStatus.SUCCEEDED
        }
