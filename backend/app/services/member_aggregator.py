"""Member profile & observation accumulator helpers for streaming import orchestration."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from app.domain.entities import (
    Group,
    MemberObservation,
    MemberProfile,
    ParsedRecord,
)
from app.domain.enums import (
    ExportTimeSource,
    MemberObservationField,
    TimeConfidence,
)
from app.domain.ids import GroupId, ImportId, MemberKey
from app.governance.bot_detector import detect_bot_candidate


def default_dataset_name(
    group: Group, accumulators: Mapping[MemberKey, MemberAccumulator], taken: Collection[str]
) -> str:
    """Group name plus covered dates, numbered when another dataset already has that name."""
    base = f"{group.group_name}{_covered_dates(accumulators, group.timezone)}"
    name, n = base, 2
    while name in taken:
        name, n = f"{base} ({n})", n + 1
    return name


def _covered_dates(accumulators: Mapping[MemberKey, MemberAccumulator], timezone: str) -> str:
    if not accumulators:
        return ""
    tz = ZoneInfo(timezone)
    first = min(a.first_ts_ms for a in accumulators.values())
    last = max(a.last_ts_ms for a in accumulators.values())
    start, end = (datetime.fromtimestamp(ts / 1000, tz=tz).date() for ts in (first, last))
    return f" {start} ~ {end}"


@dataclass
class MemberAccumulator:
    """Streaming per-import member metadata & bot-signal accumulator (zero remark)."""

    member_key: MemberKey
    uid: str | None
    uin: str | None
    first_ts_ms: int
    last_ts_ms: int
    latest_group_card: str | None = None
    latest_nickname: str | None = None
    latest_title: str | None = None
    total_messages: int = 0
    markdown_messages: int = 0

    def __post_init__(self) -> None:
        self.bot_signals: set[str] = set()
        self.group_cards: set[str] = set()
        self.nicknames: set[str] = set()
        self.titles: set[str] = set()


def accumulate_member(acc: dict[MemberKey, MemberAccumulator], rec: ParsedRecord) -> None:
    """Update streaming member accumulator with one ParsedRecord."""
    mk = rec.message.member_key
    item = acc.get(mk)
    if item is None:
        item = MemberAccumulator(
            member_key=mk,
            uid=rec.sender_uid,
            uin=rec.sender_uin,
            first_ts_ms=rec.message.ts_ms,
            last_ts_ms=rec.message.ts_ms,
        )
        acc[mk] = item

    item.uid = item.uid or rec.sender_uid
    item.uin = item.uin or rec.sender_uin
    item.first_ts_ms = min(item.first_ts_ms, rec.message.ts_ms)
    item.last_ts_ms = max(item.last_ts_ms, rec.message.ts_ms)
    item.total_messages += 1
    item.bot_signals.update(rec.bot_signals)
    if rec.message.has_markdown_elem:
        item.markdown_messages += 1

    if rec.sender_group_card:
        item.latest_group_card = rec.sender_group_card
        item.group_cards.add(rec.sender_group_card)
    if rec.sender_nickname:
        item.latest_nickname = rec.sender_nickname
        item.nicknames.add(rec.sender_nickname)
    if rec.sender_title:
        item.latest_title = rec.sender_title
        item.titles.add(rec.sender_title)


def build_member_records(
    group_id: GroupId,
    import_id: ImportId,
    acc: dict[MemberKey, MemberAccumulator],
    observed_at_ms: int | None,
    obs_source: ExportTimeSource,
    obs_confidence: TimeConfidence,
) -> tuple[list[MemberProfile], list[MemberObservation]]:
    """Materialize MemberProfile and MemberObservation batches from streaming accumulators."""
    profiles: list[MemberProfile] = []
    observations: list[MemberObservation] = []

    for mk, item in sorted(acc.items(), key=lambda kv: (kv[1].first_ts_ms, str(kv[0]))):
        assessment = detect_bot_candidate(
            raw_signals=item.bot_signals,
            total_messages=item.total_messages,
            markdown_messages=item.markdown_messages,
            group_card=item.latest_group_card,
            nickname=item.latest_nickname,
        )

        profiles.append(
            MemberProfile(
                group_id=group_id,
                member_key=mk,
                uid=item.uid,
                uin=item.uin,
                latest_group_card=item.latest_group_card,
                latest_nickname=item.latest_nickname,
                latest_title=item.latest_title,
                is_bot_candidate=assessment.is_bot_candidate,
                bot_signals=assessment.signals,
            )
        )
        for field_type, values in (
            (MemberObservationField.GROUP_CARD, item.group_cards),
            (MemberObservationField.NICKNAME, item.nicknames),
            (MemberObservationField.TITLE, item.titles),
        ):
            for val in sorted(values):
                observations.append(
                    MemberObservation(
                        group_id=group_id,
                        member_key=mk,
                        import_id=import_id,
                        field_type=field_type,
                        value=val,
                        observed_at_ms=observed_at_ms,
                        observed_time_source=obs_source,
                        observed_time_confidence=obs_confidence,
                        first_msg_ts_ms=item.first_ts_ms,
                        last_msg_ts_ms=item.last_ts_ms,
                    )
                )

    return profiles, observations
