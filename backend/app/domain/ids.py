"""Strongly-typed domain identifiers and privacy-safe display name wrapper."""

from __future__ import annotations

from typing import NewType

GroupId = NewType("GroupId", str)
ImportId = NewType("ImportId", str)
MsgId = NewType("MsgId", str)
MemberKey = NewType("MemberKey", str)
DatasetId = NewType("DatasetId", str)
SnapshotId = NewType("SnapshotId", str)
PlanId = NewType("PlanId", str)
JobId = NewType("JobId", str)
VariantHash = NewType("VariantHash", str)
SafeDisplayName = NewType("SafeDisplayName", str)


def make_member_key(uid: str | None, uin: str | None) -> MemberKey:
    """Derive a stable per-group member key: uid primary, uin fallback."""
    clean_uid = (uid or "").strip()
    if clean_uid:
        return MemberKey(f"uid:{clean_uid}")
    clean_uin = (uin or "").strip()
    if clean_uin:
        return MemberKey(f"uin:{clean_uin}")
    return MemberKey("unknown:anonymous")
