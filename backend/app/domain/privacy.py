"""Privacy policy definitions and forbidden raw-name field rules."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

UNKNOWN_MEMBER_LABEL = "未知成员"
ANONYMOUS_PREFIX = "成员#"

# Seven leak surfaces that must never be read directly for display or export.
FORBIDDEN_RAW_NAME_FIELDS: frozenset[str] = frozenset(
    {
        "sender.remark",
        "sender.name",
        "reply.data.senderName",
        "at.data.name",
        "mentions[].name",
        "forward.data.messages[].sender",
        "raw_system_or_reply_preview",
    }
)


class DisplayNamePolicy(BaseModel):
    """Immutable priority rule: custom_display_name > group_card > nickname > anonymous."""

    model_config = ConfigDict(frozen=True)

    anonymous_prefix: str = Field(default=ANONYMOUS_PREFIX)
    unknown_label: str = Field(default=UNKNOWN_MEMBER_LABEL)


class PrivacyPolicy(BaseModel):
    """Group-level privacy overrides applied across workbench, share, and AI."""

    model_config = ConfigDict(frozen=True)

    store_remark: bool = Field(default=False)
    hidden_member_keys: frozenset[str] = Field(default_factory=frozenset)
    custom_display_names: dict[str, str] = Field(default_factory=dict)
    display_policy: DisplayNamePolicy = Field(default_factory=DisplayNamePolicy)
