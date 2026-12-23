"""Two-period change explanation, exact evidence drilldown, and cross-dataset comparison."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime, tzinfo

from app.composite.attribution import (
    MIN_VALID_PER_PERIOD,
    BucketAttribution,
    attribute_buckets,
    attribute_network,
    attribute_topics,
    decompose_member_change,
)
from app.composite.comparability import DatasetFacts, check_datasets, check_periods, overlap_days
from app.composite.comparison_metrics import (
    compare_composition,
    compare_metrics,
    compute_concentration,
)
from app.composite.period_profile import (
    LocalClock,
    ScopeProfile,
    Tokenizer,
    build_profile,
    pair_key,
)
from app.composite.periods import (
    Period,
    PeriodOptions,
    PeriodPreset,
    build_period_options,
    resolve_preset,
)
from app.domain.entities import CanonicalMessage, Dataset, Group, MemberProfile
from app.domain.enums import AvailabilityStatus, InteractionScope
from app.domain.errors import InvalidPeriodError, NotFoundError
from app.domain.ids import DatasetId
from app.governance.identity import IdentityPresenter
from app.measure.context import MeasureFilter, resolve_timezone
from app.nlp.lexicon_rules import compile_lexicon_rules
from app.nlp.tokenizer import tokenize_for_analysis
from app.services.compare_models import (
    ChangeExplanation,
    DatasetComparison,
    DatasetSide,
    EvidenceResult,
    PeriodComparison,
    PeriodSide,
)
from app.services.dataset_presenter import present_messages, select_members
from app.services.workbench_service import clamp_dataset_window
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.groups import SqliteGroupRepository
from app.storage.repos.history import SqliteHistoryRepository
from app.storage.repos.lexicon import SqliteLexiconRepository

SUPPORTED_SCOPES = (
    InteractionScope.ALL,
    InteractionScope.HUMAN_ONLY,
    InteractionScope.BOT_HUMAN,
)


@dataclass(frozen=True)
class EvidenceSelector:
    """Exact predicate behind one reported number; combined with AND."""

    member_key: str | None = None
    hour: int | None = None
    weekday: int | None = None
    term: str | None = None
    pair: tuple[str, str] | None = None


def _confirmed_bots(members: Collection[MemberProfile]) -> set[str]:
    return {str(m.member_key) for m in members if m.is_bot_confirmed}


def _excluded(scope: InteractionScope, members: Collection[MemberProfile]) -> set[str]:
    """Speaker population follows ADR-002: only `human_only` removes confirmed bots."""
    return _confirmed_bots(members) if scope == InteractionScope.HUMAN_ONLY else set()


def _local_time(ts_ms: int | None, tz: tzinfo) -> datetime | None:
    return None if ts_ms is None else datetime.fromtimestamp(ts_ms / 1000, tz=tz)


class CompareService:
    """Protocol-agnostic comparison orchestration; all numbers come from pure composite code."""

    def __init__(
        self,
        *,
        group_repo: SqliteGroupRepository,
        dataset_repo: SqliteDatasetRepository,
        lexicon_repo: SqliteLexiconRepository,
        history_repo: SqliteHistoryRepository,
    ) -> None:
        self._group_repo = group_repo
        self._dataset_repo = dataset_repo
        self._lexicon_repo = lexicon_repo
        self._history_repo = history_repo

    # ---- loading -----------------------------------------------------------------------

    def _load(self, dataset_id: DatasetId) -> tuple[Dataset, Group]:
        ds = self._dataset_repo.get_dataset(dataset_id)
        if ds is None:
            raise NotFoundError(f"Dataset not found: {dataset_id}")
        group = self._group_repo.get_group_for_imports(ds.group_id, ds.import_ids)
        if group is None:
            raise NotFoundError(f"Group not found: {ds.group_id}")
        return ds, group

    @staticmethod
    def _check_scope(scope: InteractionScope) -> None:
        if scope not in SUPPORTED_SCOPES:
            raise InvalidPeriodError("对比仅支持 all / human_only / bot_human 三种互动范围")

    def _tokenizer(self, dataset: Dataset) -> Tokenizer:
        lexicon = compile_lexicon_rules(
            self._lexicon_repo.list_rules(dataset.group_id, active_only=True),
            member_names=self._dataset_repo.open_view_for_dataset(dataset).list_member_names(),
        )
        return lambda text: tokenize_for_analysis(text, lexicon)

    def _active_dates(self, dataset: Dataset, clock: LocalClock) -> set[date]:
        stamps = self._history_repo.iter_valid_timestamps(dataset)
        return {clock.parts(ts)[0] for ts in stamps}

    def _profile(
        self,
        dataset: Dataset,
        scope: InteractionScope,
        clock: LocalClock,
        members: Collection[MemberProfile],
        tokenizer: Tokenizer | None = None,
    ) -> ScopeProfile:
        view = self._dataset_repo.open_view_for_dataset(dataset)
        return build_profile(
            view.iter_messages(),
            list(view.iter_interactions(scope)),
            clock=clock,
            excluded_members=_excluded(scope, members),
            tokenizer=tokenizer,
        )

    # ---- periods -----------------------------------------------------------------------

    def get_period_options(
        self, dataset_id: DatasetId, *, timezone: str | None = None
    ) -> PeriodOptions:
        ds, group = self._load(dataset_id)
        clock = LocalClock(resolve_timezone(timezone or group.timezone))
        return build_period_options(self._active_dates(ds, clock))

    def compare_periods(
        self,
        dataset_id: DatasetId,
        *,
        preset: str = PeriodPreset.HALVES,
        anchor: str | None = None,
        custom: tuple[tuple[date, date], tuple[date, date]] | None = None,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        timezone: str | None = None,
    ) -> PeriodComparison:
        """Compare baseline A with B and explain the change by exact contributions."""
        chosen = PeriodPreset(preset)
        self._check_scope(interaction_scope)
        ds, group = self._load(dataset_id)
        tz = resolve_timezone(timezone or group.timezone)
        clock = LocalClock(tz)
        options = build_period_options(self._active_dates(ds, clock))
        if chosen == PeriodPreset.CUSTOM:
            if custom is None:
                raise InvalidPeriodError("自定义对比需要同时给出两期的开始与结束日期")
            pa, pb = Period("基期", *custom[0]), Period("对比期", *custom[1])
        else:
            pa, pb = resolve_preset(chosen, options, anchor=anchor)

        members = self._dataset_repo.open_view_for_dataset(ds).list_members()
        tokenizer = self._tokenizer(ds)
        bounds = [p.bounds_ms(tz) for p in (pa, pb)]
        a, b = (
            self._profile(
                clamp_dataset_window(ds, MeasureFilter(start_ts_ms=lo, end_ts_ms=hi)),
                interaction_scope,
                clock,
                members,
                tokenizer,
            )
            for lo, hi in bounds
        )
        da, db = pa.calendar_days, pb.calendar_days
        explanation = self._explain(a, b)
        presenter = IdentityPresenter(members)
        return PeriodComparison(
            dataset_id=str(dataset_id),
            preset=chosen,
            interaction_scope=interaction_scope,
            timezone=str(tz.key),
            period_a=self._period_side(pa, bounds[0], a),
            period_b=self._period_side(pb, bounds[1], b),
            checks=check_periods(pa, pb, a, b, options.coverage_start, options.coverage_end),
            metrics=compare_metrics(a, b, da, db),
            composition=compare_composition(a, b),
            hours=attribute_buckets(
                a.hour_counts, b.hour_counts, [da] * 24, [db] * 24, equal_length=da == db
            ),
            weekdays=_weekday_buckets(a, b, pa.weekday_occurrences(), pb.weekday_occurrences()),
            explanation=explanation,
            members=select_members(members, presenter, _mentioned_members(explanation)),
        )

    @staticmethod
    def _period_side(p: Period, bounds: tuple[int, int], profile: ScopeProfile) -> PeriodSide:
        return PeriodSide(
            label=p.label,
            start_date=p.start_date.isoformat(),
            end_date=p.end_date.isoformat(),
            start_ts_ms=bounds[0],
            end_ts_ms=bounds[1],
            calendar_days=p.calendar_days,
            active_days=profile.active_days,
        )

    @staticmethod
    def _explain(a: ScopeProfile, b: ScopeProfile) -> ChangeExplanation:
        low = min(a.valid_count, b.valid_count)
        if low < MIN_VALID_PER_PERIOD:
            status = (
                AvailabilityStatus.NOT_APPLICABLE
                if low == 0
                else AvailabilityStatus.INSUFFICIENT_SAMPLE
            )
            reason = (
                "至少一期没有有效发言，变化解释不适用"
                if low == 0
                else f"变化解释要求两期有效发言各不少于 {MIN_VALID_PER_PERIOD} 条"
                f"（当前 {a.valid_count} / {b.valid_count}）"
            )
            return ChangeExplanation(status, reason, None, None, None, None)
        first_ts = {
            k: min(p.member_first_ts[k] for p in (a, b) if k in p.member_first_ts)
            for k in a.member_first_ts.keys() | b.member_first_ts.keys()
        }
        total, per_capita = decompose_member_change(
            a.member_counts, b.member_counts, first_ts=first_ts
        )
        return ChangeExplanation(
            availability=AvailabilityStatus.OK,
            diagnostic_reason=None,
            total=total,
            per_capita=per_capita,
            topics=attribute_topics(a, b),
            network=attribute_network(a, b),
        )

    def list_evidence(
        self,
        dataset_id: DatasetId,
        selector: EvidenceSelector,
        *,
        start_ts_ms: int,
        end_ts_ms: int,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        timezone: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> EvidenceResult:
        """Return the exact messages behind a reported count, using the same predicates."""
        self._check_scope(interaction_scope)
        ds, group = self._load(dataset_id)
        scoped = clamp_dataset_window(
            ds, MeasureFilter(start_ts_ms=start_ts_ms, end_ts_ms=end_ts_ms)
        )
        view = self._dataset_repo.open_view_for_dataset(scoped)
        members = view.list_members()
        excluded = _excluded(interaction_scope, members)
        clock = LocalClock(resolve_timezone(timezone or group.timezone))
        pair_ids: set[str] | None = None
        if selector.pair is not None:
            wanted = pair_key(*selector.pair)
            pair_ids = {
                str(e.msg_id)
                for e in view.iter_interactions(interaction_scope)
                if pair_key(str(e.from_member), str(e.to_member)) == wanted
            }
        tokenizer = self._tokenizer(ds) if selector.term is not None else None

        def matches(m: CanonicalMessage) -> bool:
            if not m.is_valid or str(m.member_key) in excluded:
                return False
            if selector.member_key is not None and str(m.member_key) != selector.member_key:
                return False
            if pair_ids is not None and str(m.msg_id) not in pair_ids:
                return False
            _day, weekday, hour = clock.parts(m.ts_ms)
            if selector.hour is not None and hour != selector.hour:
                return False
            if selector.weekday is not None and weekday != selector.weekday:
                return False
            if tokenizer is None:
                return True
            return m.has_analyzable_text and selector.term in tokenizer(m.clean_text)

        total = 0
        page: list[CanonicalMessage] = []
        for m in view.iter_messages():
            if matches(m):
                if offset <= total < offset + limit:
                    page.append(m)
                total += 1
        return EvidenceResult(
            dataset_id=str(dataset_id),
            total=total,
            items=present_messages(
                self._dataset_repo.open_view_for_dataset(ds), page, members=members
            ),
        )

    # ---- datasets ----------------------------------------------------------------------

    def _dataset_side(
        self, dataset_id: DatasetId, scope: InteractionScope, timezone: str | None
    ) -> tuple[Dataset, DatasetSide, DatasetFacts, ScopeProfile]:
        ds, group = self._load(dataset_id)
        tz = resolve_timezone(timezone or group.timezone)
        clock = LocalClock(tz)
        members = self._dataset_repo.open_view_for_dataset(ds).list_members()
        profile = self._profile(ds, scope, clock, members)
        # Coverage ignores the interaction scope so switching scopes never moves the span.
        coverage = build_period_options(self._active_dates(ds, clock))
        first, last = coverage.coverage_start, coverage.coverage_end
        n = len(members)
        facts = DatasetFacts(
            group_id=str(ds.group_id),
            first_date=first,
            last_date=last,
            window_start=_local_time(ds.start_ts_ms, tz),
            window_end=_local_time(ds.end_ts_ms, tz),
            confirmed_bots=sum(m.is_bot_confirmed for m in members),
            unconfirmed_candidates=sum(
                m.is_bot_candidate and not m.is_bot_confirmed for m in members
            ),
            field_coverage={
                "sender_uid": sum(m.uid is not None for m in members) / n if n else None,
                "group_card": sum(bool(m.latest_group_card) for m in members) / n if n else None,
                "nickname": sum(bool(m.latest_nickname) for m in members) / n if n else None,
                "image_md5": (
                    profile.image_md5_known / profile.image_count if profile.image_count else None
                ),
            },
        )
        side = DatasetSide(
            dataset_id=str(ds.dataset_id),
            dataset_name=ds.name,
            group_id=str(ds.group_id),
            group_name=group.group_name,
            timezone=str(tz.key),
            import_count=len(ds.import_ids),
            first_date=first.isoformat() if first else None,
            last_date=last.isoformat() if last else None,
            span_days=facts.span_days,
            active_days=profile.active_days,
            concentration=compute_concentration(profile),
        )
        return ds, side, facts, profile

    def compare_datasets(
        self,
        dataset_a: DatasetId,
        dataset_b: DatasetId,
        *,
        interaction_scope: InteractionScope = InteractionScope.ALL,
        timezone: str | None = None,
    ) -> DatasetComparison:
        """Compare group-level aggregates only; members are never matched across sides."""
        self._check_scope(interaction_scope)
        if dataset_a == dataset_b:
            raise InvalidPeriodError("请选择两份不同的数据集")
        ds_a, side_a, facts_a, a = self._dataset_side(dataset_a, interaction_scope, timezone)
        ds_b, side_b, facts_b, b = self._dataset_side(dataset_b, interaction_scope, timezone)
        same_group = ds_a.group_id == ds_b.group_id
        shared = self._history_repo.count_shared_messages(ds_a, ds_b) if same_group else None
        da, db = facts_a.span_days, facts_b.span_days
        return DatasetComparison(
            interaction_scope=interaction_scope,
            same_group=same_group,
            side_a=side_a,
            side_b=side_b,
            checks=check_datasets(facts_a, facts_b, a, b, shared_messages=shared),
            metrics=compare_metrics(a, b, da, db),
            composition=compare_composition(a, b),
            hours=attribute_buckets(
                a.hour_counts, b.hour_counts, [da] * 24, [db] * 24, equal_length=da == db
            ),
            weekdays=_weekday_buckets(a, b, _weekday_days(facts_a), _weekday_days(facts_b)),
            overlap_days=overlap_days(facts_a, facts_b),
            shared_import_count=(
                len(set(ds_a.import_ids) & set(ds_b.import_ids)) if same_group else None
            ),
            shared_message_count=shared,
        )


def _weekday_buckets(
    a: ScopeProfile, b: ScopeProfile, days_a: list[int], days_b: list[int]
) -> BucketAttribution:
    """Equal-length periods can still hold different numbers of, say, Mondays."""
    return attribute_buckets(
        a.weekday_counts, b.weekday_counts, days_a, days_b, equal_length=days_a == days_b
    )


def _weekday_days(facts: DatasetFacts) -> list[int]:
    if facts.first_date is None or facts.last_date is None:
        return [0] * 7
    return Period("", facts.first_date, facts.last_date).weekday_occurrences()


def _mentioned_members(exp: ChangeExplanation) -> set[str]:
    keys: set[str] = set()
    for dec in (exp.total, exp.per_capita):
        for group in dec.groups if dec is not None else ():
            keys.update(m.member_key for m in group.top_members)
    if exp.network is not None:
        for pair in (*exp.network.increased_pairs, *exp.network.decreased_pairs):
            keys.update((pair.member_a, pair.member_b))
        keys.update(c.member_key for c in exp.network.core_changes)
    return keys
