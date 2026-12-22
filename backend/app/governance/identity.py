"""Single authoritative display-name and privacy-safe message reconstruction gate.

Enforces:
- DisplayName(member_key) = custom_display_name > latest_group_card > latest_nickname > 成员#NN
- Zero access to `remark`, `sender.name`, `reply.data.senderName`, `at.data.name`,
  `mentions[].name`, `forward` inner senders, or raw `system` text.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from app.domain.entities import CanonicalMessage, MemberProfile, MessageElement
from app.domain.enums import DisplayMode, ElementType
from app.domain.ids import MemberKey, MsgId, SafeDisplayName, make_member_key
from app.domain.privacy import ANONYMOUS_PREFIX, UNKNOWN_MEMBER_LABEL, DisplayNamePolicy


class IdentityPresenter:
    """Authoritative privacy-safe display name resolver and element renderer."""

    def __init__(
        self,
        members: Sequence[MemberProfile],
        *,
        policy: DisplayNamePolicy | None = None,
    ) -> None:
        self._policy = policy or DisplayNamePolicy()
        self._by_key: dict[MemberKey, MemberProfile] = {m.member_key: m for m in members}
        self._by_uin: dict[str, MemberKey] = {m.uin: m.member_key for m in members if m.uin}
        self._pseudonym_map: dict[MemberKey, str] = {
            m.member_key: f"P{idx:02d}"
            for idx, m in enumerate(
                sorted(members, key=lambda item: (item.member_seq, str(item.member_key))),
                start=1,
            )
        }

    def _anonymous_name(self, member: MemberProfile) -> SafeDisplayName:
        prefix = self._policy.anonymous_prefix or ANONYMOUS_PREFIX
        return SafeDisplayName(f"{prefix}{member.member_seq:02d}")

    def resolve(
        self,
        member_key: MemberKey | None,
        mode: DisplayMode = DisplayMode.WORKBENCH,
    ) -> SafeDisplayName:
        """Resolve `member_key` into a privacy-safe display name for the requested mode."""
        if member_key is None or str(member_key) == "unknown:anonymous":
            return SafeDisplayName(self._policy.unknown_label or UNKNOWN_MEMBER_LABEL)

        resolved_key = member_key
        if str(member_key).startswith("uin:"):
            resolved_key = self._by_uin.get(str(member_key)[4:], member_key)

        member = self._by_key.get(resolved_key)
        if member is None:
            return SafeDisplayName(self._policy.unknown_label or UNKNOWN_MEMBER_LABEL)

        if mode == DisplayMode.AI:
            return SafeDisplayName(self._pseudonym_map.get(resolved_key, "P00"))

        if mode == DisplayMode.SHARE and member.hide_in_share:
            return self._anonymous_name(member)

        for candidate in (
            member.custom_display_name,
            member.latest_group_card,
            member.latest_nickname,
        ):
            if candidate and candidate.strip():
                return SafeDisplayName(candidate.strip())

        return self._anonymous_name(member)

    def render_message_text(
        self,
        message: CanonicalMessage,
        mode: DisplayMode = DisplayMode.WORKBENCH,
        *,
        referenced_authors: Mapping[MsgId, MemberKey] | None = None,
    ) -> str:
        """Reconstruct displayable message content strictly from `content.elements`.

        - Rewrites `@` tags via `target_uid`/`target_uin` -> `resolve(...)`.
        - Rewrites reply headers via `reply_to_msg_id` -> `referenced_authors` -> `resolve(...)`.
        - Rewrites recalled / system messages using safe structured templates.
        - Never exposes forward inner messages or raw remark-bearing strings.
        """
        if message.is_recalled:
            actor = self.resolve(message.member_key, mode)
            return f"{actor} 撤回了一条消息"

        if message.is_system:
            actor = self.resolve(message.member_key, mode)
            return f"[系统消息 · {actor}]"

        return self.render_message_elements(
            message.elements,
            mode=mode,
            referenced_authors=referenced_authors,
        )

    def render_message_elements(
        self,
        elements: Sequence[MessageElement],
        *,
        mode: DisplayMode = DisplayMode.WORKBENCH,
        referenced_authors: Mapping[MsgId, MemberKey] | None = None,
    ) -> str:
        """Reconstruct a safe human-readable representation from sanitized MessageElements."""
        parts: list[str] = []
        has_text = any(e.elem_type == ElementType.TEXT and e.text for e in elements)

        for elem in elements:
            et = elem.elem_type
            if et == ElementType.TEXT:
                if elem.text:
                    parts.append(elem.text)
            elif et == ElementType.MARKDOWN:
                # Follow text-first rule so mixed messages never duplicate content.
                if not has_text and elem.text:
                    parts.append(elem.text)
            elif et == ElementType.AT:
                if elem.at_type == 1 or (elem.target_uid or "").lower() in {"all", "0"}:
                    parts.append("@全体成员")
                else:
                    target_key = make_member_key(elem.target_uid, elem.target_uin)
                    parts.append(f"@{self.resolve(target_key, mode)}")
            elif et == ElementType.REPLY:
                ref_author: MemberKey | None = None
                if elem.referenced_msg_id is not None and referenced_authors is not None:
                    ref_author = referenced_authors.get(elem.referenced_msg_id)
                if ref_author is None and elem.target_uin and mode == DisplayMode.WORKBENCH:
                    ref_author = self._by_uin.get(elem.target_uin)
                target_label = self.resolve(ref_author, mode)
                parts.append(f"[回复 {target_label}]")
            elif et == ElementType.IMAGE:
                label = "表情包" if elem.sub_type == "sticker" else "图片"
                parts.append(f"[{label}]")
            elif et == ElementType.FACE:
                parts.append(f"[表情:{elem.face_id or 'unknown'}]")
            elif et == ElementType.MARKET_FACE:
                parts.append(f"[商城表情:{elem.tab_name or elem.emoji_id or 'unknown'}]")
            elif et == ElementType.FORWARD:
                count = elem.forward_message_count or 0
                parts.append(f"[合并转发 {count} 条消息]")
            elif et == ElementType.VIDEO:
                parts.append("[视频]")
            elif et == ElementType.AUDIO:
                parts.append("[语音]")
            elif et == ElementType.FILE:
                ext = elem.extra_json.get("ext")
                parts.append(f"[文件.{ext}]" if ext else "[文件]")
            elif et == ElementType.JSON:
                parts.append(f"[卡片:{elem.app_name or '分享'}]")
            elif et == ElementType.WALLET:
                parts.append("[红包/转账]")
            elif et == ElementType.SYSTEM:
                parts.append("[系统提示]")

        return " ".join(p for p in parts if p).strip()
