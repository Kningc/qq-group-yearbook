"""Cross-import conflict audit separating four difference categories (ADR-004 §2)."""

from __future__ import annotations

from collections import Counter, defaultdict

from app.composite.variant_diff import DifferenceCategory, categorize, diff_variants
from app.domain.entities import CanonicalMessage, Dataset, ImportRecord
from app.domain.enums import MemberObservationField, TimeConfidence
from app.domain.history import ConflictSource
from app.domain.ids import DatasetId, ImportId, MemberKey, MsgId
from app.governance.identity import IdentityPresenter
from app.services.dataset_presenter import select_members
from app.services.history_models import (
    ConflictAudit,
    IdentityDifference,
    MediaPathAudit,
    MessageConflict,
    PresentedVariant,
)
from app.storage.repos.assets import SqliteAssetRepository
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.history import SqliteHistoryRepository

_DECISION_TEXT = {
    "high_confidence": "来源的导出时间为高可信，优先于推断或未知时间",
    "export_time": "两份导出时间均为高可信，取较新的一份",
    "imported_at": "导出时间不足以排序，取较晚导入的一份",
    "import_id": "其余条件相同，按导入编号确定",
}


def _decided_by(winner: ImportRecord, runner_up: ImportRecord) -> str:
    """Name the first ADR-004 §2.1 rule separating the winner from the best other variant."""
    winner_high = winner.export_time_confidence == TimeConfidence.HIGH
    other_high = runner_up.export_time_confidence == TimeConfidence.HIGH
    if winner_high != other_high:
        return "high_confidence"
    if winner_high and winner.export_time_ms != runner_up.export_time_ms:
        return "export_time"
    if winner.imported_at_ms != runner_up.imported_at_ms:
        return "imported_at"
    return "import_id"


class ConflictAuditService:
    """Explains what differs between imports and why the effective variant was chosen."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        dataset_repo: SqliteDatasetRepository,
        asset_repo: SqliteAssetRepository,
        history_repo: SqliteHistoryRepository,
    ) -> None:
        self._group_repo = group_repo
        self._dataset_repo = dataset_repo
        self._asset_repo = asset_repo
        self._history_repo = history_repo

    def _present_conflict(
        self,
        sources: list[ConflictSource],
        imports: dict[ImportId, ImportRecord],
        presenter: IdentityPresenter,
        authors: dict[MsgId, MemberKey],
        category: DifferenceCategory,
        contradicting: set[str],
        completing: set[str],
    ) -> MessageConflict:
        winner = sources[0]
        by_hash: dict[str, list[ConflictSource]] = defaultdict(list)
        for s in sources:
            by_hash[str(s.message.variant_hash)].append(s)
        runner_up = next(
            s for s in sources if s.message.variant_hash != winner.message.variant_hash
        )
        rule = _decided_by(imports[winner.import_id], imports[runner_up.import_id])
        return MessageConflict(
            msg_id=str(winner.msg_id),
            ts_ms=winner.message.ts_ms,
            category=category,
            contradicting_fields=sorted(contradicting),
            completing_fields=sorted(completing - contradicting),
            effective_import_id=str(winner.import_id),
            decided_by=rule,
            decision_text=_DECISION_TEXT[rule],
            variants=[
                self._present_variant(
                    vh, group, vh == winner.message.variant_hash, presenter, authors
                )
                for vh, group in by_hash.items()
            ],
        )

    @staticmethod
    def _present_variant(
        variant_hash: str,
        sources: list[ConflictSource],
        is_effective: bool,
        presenter: IdentityPresenter,
        authors: dict[MsgId, MemberKey],
    ) -> PresentedVariant:
        msg: CanonicalMessage = sources[0].message
        return PresentedVariant(
            variant_hash=variant_hash[:12],
            import_ids=[str(s.import_id) for s in sources],
            is_effective=is_effective,
            is_recalled=msg.is_recalled,
            is_system=msg.is_system,
            ts_ms=msg.ts_ms,
            member_key=str(msg.member_key),
            sender_display_name=presenter.resolve(msg.member_key),
            rendered_text=presenter.render_message_text(msg, referenced_authors=authors),
            reply_to_msg_id=str(msg.reply_to_msg_id) if msg.reply_to_msg_id else None,
            element_types=sorted({e.elem_type.value for e in msg.elements}),
        )

    def _identity_differences(
        self, dataset: Dataset, presenter: IdentityPresenter
    ) -> list[IdentityDifference]:
        values, present = self._history_repo.list_observed_values(
            dataset.group_id, dataset.import_ids
        )
        table: dict[tuple[MemberKey, MemberObservationField], dict[ImportId, list[str]]] = (
            defaultdict(dict)
        )
        for v in values:
            table[(v.member_key, v.field_type)].setdefault(v.import_id, []).append(v.value)
        result: list[IdentityDifference] = []
        for (mk, field_type), by_import in sorted(table.items(), key=lambda kv: kv[0]):
            spoke_in = [i for i in dataset.import_ids if mk in present[i]]
            if len(spoke_in) < 2 or len({tuple(by_import.get(i, [])) for i in spoke_in}) < 2:
                continue
            result.append(
                IdentityDifference(
                    member_key=str(mk),
                    display_name=presenter.resolve(mk),
                    field_type=field_type,
                    values_by_import={str(i): by_import.get(i, []) for i in spoke_in},
                )
            )
        return result

    def _media_audits(
        self, dataset: Dataset, offset: int, limit: int
    ) -> tuple[int, list[MediaPathAudit]]:
        diffs = self._history_repo.list_media_path_differences(dataset)
        page = diffs[offset : offset + limit]
        availability = {
            imp: self._asset_repo.resolve_batch_availability(
                dataset.group_id, [d.md5 for d in page], dataset_import_ids=(imp,)
            )
            for imp in dataset.import_ids
        }
        return len(diffs), [
            MediaPathAudit(
                md5=d.md5,
                asset_type=d.asset_type,
                sub_type=d.sub_type,
                paths_by_import={str(k): list(v) for k, v in d.paths_by_import.items()},
                available_by_import={
                    str(imp): availability[imp].get(d.md5, (False, False)) == (True, False)
                    for imp in d.paths_by_import
                },
            )
            for d in page
        ]

    def audit_conflicts(
        self,
        dataset_id: DatasetId,
        *,
        category: str = DifferenceCategory.MESSAGE_FACT.value,
        limit: int = 50,
        offset: int = 0,
    ) -> ConflictAudit:
        """List one difference category with exact totals for all four."""
        wanted = DifferenceCategory(category)
        view = self._dataset_repo.open_view(dataset_id)
        ds = view.dataset
        members = view.list_members()
        presenter = IdentityPresenter(members)
        by_id = {i.import_id: i for i in self._group_repo.list_imports(ds.group_id)}
        imports = [by_id[i] for i in ds.import_ids if i in by_id]
        import_map = {i.import_id: i for i in imports}

        totals: Counter[str] = Counter({c.value: 0 for c in DifferenceCategory})
        # Media audits list path differences first, then messages differing only by address.
        media_total, media_page = self._media_audits(ds, offset, limit)
        totals[DifferenceCategory.MEDIA_PATH.value] = media_total
        selected: list[tuple[list[ConflictSource], DifferenceCategory, set[str], set[str]]] = []
        for sources in self._history_repo.iter_conflicts(ds):
            contradicting: set[str] = set()
            completing: set[str] = set()
            unique = list({s.message.variant_hash: s.message for s in sources}.values())
            for i, first in enumerate(unique):
                for second in unique[i + 1 :]:
                    diff = diff_variants(first, second)
                    contradicting.update(diff.contradicting_fields)
                    completing.update(diff.completing_fields)
            kind = categorize(contradicting, completing)
            if kind == wanted and offset <= totals[kind.value] < offset + limit:
                selected.append((sources, kind, contradicting, completing))
            totals[kind.value] += 1

        identities = self._identity_differences(ds, presenter)
        totals[DifferenceCategory.IDENTITY_OBSERVATION.value] = len(identities)

        authors: dict[MsgId, MemberKey] = {}
        for sources, *_ in selected:
            for s in sources:
                ref_id = s.message.reply_to_msg_id
                if ref_id is not None and ref_id not in authors:
                    ref = view.get_message(ref_id)
                    if ref is not None:
                        authors[ref_id] = ref.member_key
        messages = [
            self._present_conflict(s, import_map, presenter, authors, kind, contra, comp)
            for s, kind, contra, comp in selected
        ]
        is_identity = wanted == DifferenceCategory.IDENTITY_OBSERVATION
        identity_page = identities[offset : offset + limit] if is_identity else []
        shown = {v.member_key for m in messages for v in m.variants}
        shown.update(i.member_key for i in identity_page)
        return ConflictAudit(
            dataset_id=str(dataset_id),
            category=wanted,
            totals=dict(totals),
            total=totals[wanted.value],
            imports=imports,
            messages=messages,
            identities=identity_page,
            media_paths=media_page if wanted == DifferenceCategory.MEDIA_PATH else [],
            members=select_members(members, presenter, shown),
        )
