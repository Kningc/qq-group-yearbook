"""Privacy priority overrides, share-safe identity, account scrubbing, & copy scan."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.entities import MemberProfile
from app.domain.enums import DisplayMode
from app.domain.ids import GroupId, MemberKey
from app.domain.placeholders import MEMBER_PLACEHOLDER_RE
from app.governance.contact_scrub import (
    contains_contact,
    matches_single_char_context,
    normalize_width,
    replace_single_char_context,
    scrub_accounts_in_text,
    sub_ci,
)
from app.governance.identity import IdentityPresenter
from app.governance.invisible import clean_unicode


@dataclass(frozen=True)
class LivePrivacyContext:
    """Resolved live privacy state merging frozen snapshot, live DB, & persistent overrides."""

    effective_members: tuple[MemberProfile, ...]
    members_by_key: Mapping[str, MemberProfile]
    presenter: IdentityPresenter
    hidden_keys: frozenset[str]
    hidden_sensitive_terms: tuple[str, ...]
    hidden_name_to_anon: tuple[tuple[str, str], ...]
    hidden_single_char_to_anon: tuple[tuple[str, str], ...]
    all_name_to_anon: tuple[tuple[str, str], ...]
    all_single_char_to_anon: tuple[tuple[str, str], ...]
    known_account_tokens: tuple[str, ...]
    anonymous_mode: bool
    privacy_changed_since_snapshot: bool


def build_live_privacy_context(
    *,
    group_id: GroupId,
    snapshot_member_dir: Mapping[str, Mapping[str, Any]],
    live_members: Sequence[MemberProfile],
    persisted_overrides: Sequence[Mapping[str, Any]] = (),
    anonymous_mode: bool = False,
) -> LivePrivacyContext:
    """Merge frozen snapshot member directory with live DB & persistent privacy overrides.

    Priority: live DB `members` > persisted `member_privacy_overrides` > frozen snapshot.
    Explicitly tracks `hide_overridden` and `custom_name_overridden` so both hiding and
    un-hiding / clearing survive source import deletion.
    """
    live_by_key = {str(m.member_key): m for m in live_members}
    ov_by_key = {str(o["member_key"]): o for o in persisted_overrides if o.get("member_key")}
    all_keys = sorted(set(snapshot_member_dir.keys()) | set(live_by_key.keys()) | set(ov_by_key))

    merged: list[MemberProfile] = []
    hidden_keys: set[str] = set()
    sensitive_terms: set[str] = set()
    hidden_pairs: list[tuple[str, str]] = []
    hidden_single_pairs: list[tuple[str, str]] = []
    all_pairs: list[tuple[str, str]] = []
    all_single_pairs: list[tuple[str, str]] = []
    account_tokens: set[str] = set()
    privacy_changed = False

    for idx, mk in enumerate(all_keys, start=1):
        snap_entry = snapshot_member_dir.get(mk) or {}
        live_m = live_by_key.get(mk)
        ov = ov_by_key.get(mk)

        has_snap_seq = "member_seq" in snap_entry and snap_entry["member_seq"] is not None
        snap_hidden = bool(snap_entry.get("hide_in_share", False))
        snap_custom = snap_entry.get("custom_display_name")
        snap_card = snap_entry.get("latest_group_card")
        snap_nick = snap_entry.get("latest_nickname")
        snap_title = snap_entry.get("latest_title")
        snap_seq = int(snap_entry["member_seq"]) if has_snap_seq else idx
        snap_bot = bool(snap_entry.get("is_bot_confirmed", False))

        if live_m is not None:
            eff_hidden = live_m.hide_in_share
            eff_custom = live_m.custom_display_name
            eff_card = live_m.latest_group_card or (str(snap_card) if snap_card else None)
            eff_nick = live_m.latest_nickname or (str(snap_nick) if snap_nick else None)
            eff_title = live_m.latest_title or (str(snap_title) if snap_title else None)
            eff_seq = snap_seq if has_snap_seq else live_m.member_seq
            eff_bot = snap_bot if snap_entry else live_m.is_bot_confirmed
            if live_m.uid and len(live_m.uid.strip()) >= 5:
                account_tokens.add(live_m.uid.strip())
            if live_m.uin and len(live_m.uin.strip()) >= 5:
                account_tokens.add(live_m.uin.strip())
            if snap_entry and (eff_hidden != snap_hidden or eff_custom != snap_custom):
                privacy_changed = True
        elif ov is not None:
            if bool(ov.get("hide_overridden")):
                eff_hidden = bool(ov.get("hide_in_share", False))
            else:
                eff_hidden = bool(ov.get("hide_in_share", False)) or snap_hidden
            ov_custom = ov.get("custom_display_name")
            if bool(ov.get("custom_name_overridden")):
                eff_custom = str(ov_custom) if ov_custom is not None else None
            elif ov_custom is not None:
                eff_custom = str(ov_custom)
            else:
                eff_custom = str(snap_custom) if snap_custom else None
            eff_card = str(snap_card) if snap_card else None
            eff_nick = str(snap_nick) if snap_nick else None
            eff_title = str(snap_title) if snap_title else None
            eff_seq = snap_seq if has_snap_seq else int(ov.get("member_seq", idx))
            eff_bot = snap_bot
            if snap_entry and (eff_hidden != snap_hidden or eff_custom != snap_custom):
                privacy_changed = True
        else:
            eff_hidden = snap_hidden
            eff_custom = str(snap_custom) if snap_custom else None
            eff_card = str(snap_card) if snap_card else None
            eff_nick = str(snap_nick) if snap_nick else None
            eff_title = str(snap_title) if snap_title else None
            eff_seq = snap_seq
            eff_bot = snap_bot

        if ov is not None:
            for acc in ov.get("known_accounts") or []:
                s_acc = str(acc).strip()
                if len(s_acc) >= 5:
                    account_tokens.add(s_acc)
        if ":" in mk:
            suffix = mk.split(":", 1)[1].strip()
            if len(suffix) >= 5:
                account_tokens.add(suffix)

        anon_label = f"成员#{eff_seq:02d}"
        member_names: set[str] = set()
        single_chars: set[str] = set()
        raw_cands: list[str] = [
            cand.strip()
            for cand in (
                eff_custom,
                eff_card,
                eff_nick,
                str(snap_custom) if snap_custom else None,
                str(snap_card) if snap_card else None,
                str(snap_nick) if snap_nick else None,
            )
            if cand and cand.strip()
        ]
        if ov is not None:
            for kn in ov.get("known_names") or []:
                if isinstance(kn, str) and kn.strip():
                    raw_cands.append(kn.strip())

        for cand in raw_cands:
            if len(cand) >= 2:
                member_names.add(cand)
            elif len(cand) == 1:
                single_chars.add(cand)

        for n in member_names:
            all_pairs.append((n, anon_label))
        for ch in sorted(single_chars):
            all_single_pairs.append((ch, anon_label))

        if eff_hidden:
            hidden_keys.add(mk)
            for n in member_names:
                sensitive_terms.add(n)
                hidden_pairs.append((n, anon_label))
            for ch in sorted(single_chars):
                hidden_single_pairs.append((ch, anon_label))

        merged.append(
            MemberProfile(
                group_id=group_id,
                member_key=MemberKey(mk),
                uid=None,
                uin=None,
                latest_group_card=eff_card,
                latest_nickname=eff_nick,
                latest_title=eff_title,
                custom_display_name=eff_custom,
                is_bot_candidate=False,
                bot_signals=(),
                is_bot_confirmed=eff_bot,
                hide_in_share=eff_hidden or anonymous_mode,
                member_seq=eff_seq,
            )
        )

    presenter = IdentityPresenter(merged)
    hidden_pairs.sort(key=lambda kv: (-len(kv[0]), kv[0]))
    all_pairs.sort(key=lambda kv: (-len(kv[0]), kv[0]))
    return LivePrivacyContext(
        effective_members=tuple(merged),
        members_by_key={str(m.member_key): m for m in merged},
        presenter=presenter,
        hidden_keys=frozenset(hidden_keys),
        hidden_sensitive_terms=tuple(sorted(sensitive_terms, key=lambda s: (-len(s), s))),
        hidden_name_to_anon=tuple(dict.fromkeys(hidden_pairs)),
        hidden_single_char_to_anon=tuple(dict.fromkeys(hidden_single_pairs)),
        all_name_to_anon=tuple(dict.fromkeys(all_pairs)),
        all_single_char_to_anon=tuple(dict.fromkeys(all_single_pairs)),
        known_account_tokens=tuple(sorted(account_tokens, key=lambda s: (-len(s), s))),
        anonymous_mode=anonymous_mode,
        privacy_changed_since_snapshot=privacy_changed,
    )


def contains_account_or_contact(text: str, privacy_ctx: LivePrivacyContext) -> bool:
    """Return True if text contains any contact pattern or known member account token."""
    return contains_contact(text, privacy_ctx.known_account_tokens)


def resolve_safe_share_name(privacy_ctx: LivePrivacyContext, member_key: str) -> str:
    """Resolve a share-safe display name that NEVER exposes uid/uin/contact numbers."""
    resolved = str(privacy_ctx.presenter.resolve(MemberKey(member_key), DisplayMode.SHARE))
    if not contains_account_or_contact(resolved, privacy_ctx):
        return resolved
    member = privacy_ctx.members_by_key.get(member_key)
    if member is not None:
        if member.hide_in_share or privacy_ctx.anonymous_mode:
            return f"成员#{member.member_seq:02d}"
        for fallback in (member.latest_group_card, member.latest_nickname):
            cand = (fallback or "").strip()
            if cand and not contains_account_or_contact(cand, privacy_ctx):
                return cand
        return f"成员#{member.member_seq:02d}"
    return "匿名成员"


def resolve_safe_share_title(privacy_ctx: LivePrivacyContext, title: str | None) -> str | None:
    """Return a share-safe title snapshot, stripping titles that leak accounts or hidden names."""
    cleaned = (title or "").strip()
    if not cleaned:
        return None
    if contains_account_or_contact(cleaned, privacy_ctx):
        return None
    if contains_sensitive_share_term(cleaned, privacy_ctx):
        return None
    return cleaned


def resolve_member_placeholders(
    text: str,
    privacy_ctx: LivePrivacyContext,
    *,
    field_label: str,
) -> tuple[str, list[str]]:
    """Dynamically map `{{member:member_key}}` placeholders to current live safe display names."""
    if not text or "{{member:" not in text.replace(" ", ""):
        return text, []

    flags: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        raw_mk = match.group(1).strip()
        safe = resolve_safe_share_name(privacy_ctx, raw_mk)
        if raw_mk in privacy_ctx.hidden_keys:
            flags.append(
                f"「{field_label}」中的成员占位符指向已隐藏成员，"
                f"已动态替换为匿名代号「{safe}」并标记待人工复核"
            )
        return safe

    resolved = MEMBER_PLACEHOLDER_RE.sub(_replace, text)
    return resolved, list(dict.fromkeys(flags))


def scan_manual_copy_privacy(
    labeled_texts: Sequence[tuple[str, str]],
    privacy_ctx: LivePrivacyContext,
) -> list[str]:
    """Scan user-authored & pinned text for hidden-member names (incl. contextual 1-char names)."""
    if not privacy_ctx.hidden_sensitive_terms and not privacy_ctx.hidden_single_char_to_anon:
        return []

    warnings: list[str] = []
    for label, text in labeled_texts:
        if not text:
            continue
        low = _comparable(text)
        hit_multi = any(_comparable(term) in low for term in privacy_ctx.hidden_sensitive_terms)
        hit_single = any(
            matches_single_char_context(text, ch)
            for ch, _ in privacy_ctx.hidden_single_char_to_anon
        )
        if hit_multi or hit_single:
            warnings.append(
                f"文案「{label}」包含已隐藏成员的名称关键词，导出时已自动匿名遮蔽，请人工复核"
            )
    return list(dict.fromkeys(warnings))


def _comparable(text: str) -> str:
    return normalize_width(clean_unicode(text)).lower()


def sanitize_share_text(
    text: str,
    privacy_ctx: LivePrivacyContext,
    *,
    mask_hidden_names: bool = True,
    mask_all_names_if_anon: bool = True,
) -> str:
    """Case/width-insensitively scrub accounts and hidden/anonymous member names from share text."""
    if not text:
        return text

    out = scrub_accounts_in_text(text, privacy_ctx.known_account_tokens)

    if mask_all_names_if_anon and privacy_ctx.anonymous_mode:
        for name, anon in privacy_ctx.all_name_to_anon:
            out = sub_ci(out, name, anon)
        for ch, anon in privacy_ctx.all_single_char_to_anon:
            out = replace_single_char_context(out, ch, anon)
    elif mask_hidden_names:
        for name, anon in privacy_ctx.hidden_name_to_anon:
            out = sub_ci(out, name, anon)
        for ch, anon in privacy_ctx.hidden_single_char_to_anon:
            out = replace_single_char_context(out, ch, anon)

    return out


def contains_sensitive_share_term(text: str, privacy_ctx: LivePrivacyContext) -> bool:
    """Return True if a short token/term matches a known account or hidden/anonymous name."""
    if not text:
        return False
    if contains_account_or_contact(text, privacy_ctx):
        return True
    low = _comparable(text)
    if privacy_ctx.anonymous_mode:
        return any(_comparable(name) in low for name, _ in privacy_ctx.all_name_to_anon)
    return any(_comparable(term) in low for term in privacy_ctx.hidden_sensitive_terms)
