"""Bot candidate auto-detector based on structural signals and safe naming features.

Privacy invariant:
- Only inspects structural message signals (`inline_keyboard.botAppid`, `markdown` ratio)
  and safe observed names (`latest_group_card`, `latest_nickname`). NEVER touches `remark`.
- Marks `is_bot_candidate = True` with transparent reasons; NEVER sets `is_bot_confirmed = True`
  automatically so default statistics stay untouched until explicit user confirmation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_BOT_NAME_RE = re.compile(
    r"(?i)(?:^|[\s_\-\[\(（【·])(?:bot|机器人|小助手|群管家|q群管家|小冰)(?:$|[\s_\-\]\)）】·0-9])"
    r"|(?:bot|机器人|群管家|小助手)$",
)

_HIGH_MARKDOWN_RATIO_THRESHOLD = 0.05
_HIGH_MARKDOWN_MIN_TOTAL = 5
_HIGH_MARKDOWN_MIN_ABS = 3


@dataclass(frozen=True)
class BotAssessment:
    """Result of evaluating whether a group member is a bot candidate."""

    is_bot_candidate: bool
    signals: tuple[str, ...]
    reasons: tuple[str, ...]


def detect_bot_candidate(
    *,
    raw_signals: set[str] | tuple[str, ...],
    total_messages: int,
    markdown_messages: int,
    group_card: str | None = None,
    nickname: str | None = None,
) -> BotAssessment:
    """Evaluate structural + safe naming signals to identify bot candidates."""
    signals: set[str] = set(raw_signals)
    ratio = (markdown_messages / total_messages) if total_messages > 0 else 0.0

    if (
        total_messages >= _HIGH_MARKDOWN_MIN_TOTAL and ratio >= _HIGH_MARKDOWN_RATIO_THRESHOLD
    ) or markdown_messages >= _HIGH_MARKDOWN_MIN_ABS:
        signals.add(f"high_markdown_ratio:{markdown_messages}/{total_messages}")

    for candidate_name in (group_card, nickname):
        if not candidate_name:
            continue
        match = _BOT_NAME_RE.search(candidate_name.strip())
        if match:
            token = match.group(0).strip()
            if token:
                signals.add(f"name_pattern:{token.lower()}")
            break

    has_keyboard = any(s.startswith("inline_keyboard") for s in signals)
    has_high_md = any(s.startswith("high_markdown_ratio") for s in signals)
    has_name_sig = any(s.startswith("name_pattern:") for s in signals)
    is_candidate = has_keyboard or has_high_md or has_name_sig

    sorted_signals = tuple(sorted(signals))
    return BotAssessment(
        is_bot_candidate=is_candidate,
        signals=sorted_signals,
        reasons=explain_bot_signals(sorted_signals),
    )


def explain_bot_signals(signals: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Convert canonical bot signal codes into concise human-readable diagnostic reasons."""
    reasons: list[str] = []
    for sig in signals:
        if sig.startswith("inline_keyboard:botAppid:"):
            appid = sig.split("inline_keyboard:botAppid:", 1)[1]
            reasons.append(f"含机器人交互按钮（inline_keyboard.botAppid={appid}）")
        elif sig == "inline_keyboard":
            reasons.append("含机器人交互按钮（inline_keyboard）")
        elif sig.startswith("high_markdown_ratio:"):
            frac = sig.split("high_markdown_ratio:", 1)[1]
            reasons.append(f"高比例 Markdown 富文本发言（{frac}）")
        elif sig == "high_markdown_ratio":
            reasons.append("高比例 Markdown 富文本发言（≥5%）")
        elif sig == "markdown_element":
            reasons.append("发送过 Markdown 富文本消息")
        elif sig.startswith("name_pattern:"):
            tok = sig.split("name_pattern:", 1)[1]
            reasons.append(f"群名片/昵称匹配机器人命名特征（{tok}）")
        else:
            reasons.append(sig)
    return tuple(reasons)
