"""Privacy-safe presentation helpers for datasets, members, messages, and context windows."""

from __future__ import annotations

import itertools
from collections.abc import Sequence

from app.domain.entities import CanonicalMessage, MemberProfile
from app.domain.enums import DisplayMode, InteractionScope
from app.domain.ids import MemberKey, MsgId
from app.domain.ports import DatasetView
from app.governance.bot_detector import explain_bot_signals
from app.governance.identity import IdentityPresenter
from app.services.models import DatasetSummary, PresentedMember, PresentedMessage


def present_member(
    member: MemberProfile,
    presenter: IdentityPresenter,
    mode: DisplayMode = DisplayMode.WORKBENCH,
) -> PresentedMember:
    """Convert a MemberProfile into a privacy-safe PresentedMember via IdentityPresenter."""
    return PresentedMember(
        member_key=member.member_key,
        display_name=presenter.resolve(member.member_key, mode),
        latest_group_card=member.latest_group_card,
        latest_nickname=member.latest_nickname,
        custom_display_name=member.custom_display_name,
        latest_title=member.latest_title,
        is_bot_candidate=member.is_bot_candidate,
        is_bot_confirmed=member.is_bot_confirmed,
        hide_in_share=member.hide_in_share,
        bot_signals=member.bot_signals,
        bot_reasons=explain_bot_signals(member.bot_signals),
    )


def present_messages(
    view: DatasetView,
    messages: Sequence[CanonicalMessage],
    *,
    members: Sequence[MemberProfile] | None = None,
    mode: DisplayMode = DisplayMode.WORKBENCH,
) -> list[PresentedMessage]:
    """Render a sequence of CanonicalMessages through IdentityPresenter with reply author lookup."""
    effective_members = members if members is not None else view.list_members()
    presenter = IdentityPresenter(effective_members)
    author_map: dict[MsgId, MemberKey] = {m.msg_id: m.member_key for m in messages}
    for m in messages:
        if m.reply_to_msg_id is not None and m.reply_to_msg_id not in author_map:
            ref = view.get_message(m.reply_to_msg_id)
            if ref is not None:
                author_map[ref.msg_id] = ref.member_key

    return [
        PresentedMessage(
            msg_id=str(m.msg_id),
            ts_ms=m.ts_ms,
            seq_raw=m.seq_raw,
            member_key=m.member_key,
            sender_display_name=presenter.resolve(m.member_key, mode),
            rendered_text=presenter.render_message_text(
                m, mode=mode, referenced_authors=author_map
            ),
            clean_text=m.clean_text,
            is_valid=m.is_valid,
            is_system=m.is_system,
            is_recalled=m.is_recalled,
            reply_to_msg_id=str(m.reply_to_msg_id) if m.reply_to_msg_id is not None else None,
            element_types=tuple(sorted({e.elem_type.value for e in m.elements})),
        )
        for m in messages
    ]


def build_dataset_summary(
    view: DatasetView,
    *,
    mode: DisplayMode = DisplayMode.WORKBENCH,
) -> DatasetSummary:
    """Build a privacy-safe DatasetSummary including four-way interaction partition."""
    counts = view.get_counts()
    members = view.list_members()
    presenter = IdentityPresenter(members)

    interaction_counts = {
        scope.value: sum(1 for _ in view.iter_interactions(scope))
        for scope in (
            InteractionScope.ALL,
            InteractionScope.HUMAN_ONLY,
            InteractionScope.BOT_HUMAN,
            InteractionScope.BOT_BOT,
        )
    }
    presented_members = [present_member(m, presenter, mode) for m in members]
    return DatasetSummary(
        dataset=view.dataset,
        counts=counts,
        interaction_counts=interaction_counts,
        members=presented_members,
    )


def list_presented_messages(
    view: DatasetView,
    *,
    mode: DisplayMode = DisplayMode.WORKBENCH,
    limit: int = 50,
    offset: int = 0,
) -> list[PresentedMessage]:
    """Slice and present messages from a DatasetView."""
    page_msgs = list(itertools.islice(view.iter_messages(), offset, offset + limit))
    return present_messages(view, page_msgs, mode=mode)


def select_members(
    members: Sequence[MemberProfile], presenter: IdentityPresenter, keys: set[str]
) -> dict[str, PresentedMember]:
    """Privacy-safe directory limited to the members a response actually mentions."""
    return {
        str(m.member_key): present_member(m, presenter)
        for m in members
        if str(m.member_key) in keys
    }
