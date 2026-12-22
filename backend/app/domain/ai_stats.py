"""Deterministic `{{stat:...}}` table built from Class-A metric payloads (ADR-005 §6–§7).

Generation, verification, and report rendering share this table, so a number in AI copy is
always the number the local statistics produced for that very report.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from app.domain.placeholders import STAT_PLACEHOLDER_RE

HIDDEN_STAT_TEXT = "若干"

# Which statistics (by key prefix) one report chapter may talk about.
MODULE_STAT_PREFIXES: dict[str, tuple[str, ...]] = {
    "group-overview": ("group.",),
    "time-rhythm": ("time.",),
    "topics-words": ("word.",),
    "memes-repeats": ("meme.",),
    "emotes-stickers": ("emote.",),
    "social-network": ("social.",),
    "events-highlights": ("group.", "time."),
    "group-records": ("rec.", "time."),
    "annual-comparison": ("month.",),
    "epilogue": ("group.", "time."),
}


@dataclass(frozen=True)
class StatValue:
    key: str
    label: str
    text: str
    member_key: str | None = None


def member_stat_key(member_key: str, field: str) -> str:
    return f"member/{member_key}/{field}"


def member_of_stat(key: str) -> str | None:
    """Member behind a personal statistic, or None for group statistics."""
    match = re.fullmatch(r"member/(.+)/[a-z_]+", key)
    return match.group(1) if match else None


def _num(value: Any) -> str:
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.1f}"
    return f"{int(value):,}"


def _pct(value: Any) -> str:
    return f"{float(value) * 100:.1f}%"


def build_stat_table(metrics: Mapping[str, Any]) -> dict[str, StatValue]:
    """Flatten the metrics of one snapshot into labelled, display-ready values."""
    out: dict[str, StatValue] = {}

    def data(metric_id: str) -> dict[str, Any]:
        entry = metrics.get(metric_id)
        payload = entry.get("data") if isinstance(entry, Mapping) else None
        return payload if isinstance(payload, dict) else {}

    def add(key: str, label: str, text: str, member_key: str | None = None) -> None:
        out[key] = StatValue(key, label, text, member_key)

    ov = data("group.overview")
    if ov:
        funnel = ov.get("funnel") or {}
        add("group.valid_messages", "有效发言条数", _num(funnel.get("valid_message_count", 0)))
        add("group.speakers", "发言人数", _num(ov.get("speaker_count", 0)))
        add("group.active_days", "有发言的天数", _num(ov.get("active_days", 0)))
        add("group.span_days", "覆盖自然日", _num(ov.get("span_calendar_days", 0)))
        add("group.avg_active_day", "活跃日日均条数", _num(ov.get("avg_per_active_day", 0)))

    rhythm, daily = data("time.rhythm"), data("time.daily")
    if rhythm:
        add("time.peak_hour", "最活跃的小时", f"{int(rhythm.get('peak_hour', 0)):02d}:00")
        night = (rhythm.get("periods") or {}).get("night") or {}
        add("time.night_share", "深夜发言占比", _pct(night.get("share", 0)))
        weekend = rhythm.get("weekend") or {}
        add("time.weekend_share", "周末发言占比", _pct(weekend.get("weekend_share", 0)))
        for row in rhythm.get("monthly") or []:
            add(f"month.{row['month']}", f"{row['month']} 发言条数", _num(row["count"]))
    if daily.get("busiest_day"):
        add("time.busiest_day", "最忙的一天", str(daily["busiest_day"]["date"]))
        add("time.busiest_day_count", "最忙一天条数", _num(daily["busiest_day"]["count"]))
    if daily.get("busiest_minute"):
        add("time.busiest_minute_count", "最忙一分钟条数", _num(daily["busiest_minute"]["count"]))

    for idx, row in enumerate((data("word.overview").get("cloud") or [])[:5], start=1):
        add(f"word.top{idx}_mentions", f"第 {idx} 热词提及条数", _num(row["doc_freq"]))
        add(f"word.top{idx}_users", f"第 {idx} 热词使用人数", _num(row["unique_users"]))

    repeat = data("meme.overview").get("repeat") or {}
    if repeat:
        add("meme.chain_count", "多人复读次数", _num(repeat.get("chain_count", 0)))
        add("meme.longest_chain", "最长复读条数", _num(repeat.get("longest_chain", 0)))

    emote = data("emote.overview")
    if emote:
        add("emote.total", "表情使用总次数", _num(emote.get("total_emote_count", 0)))
        add("emote.stickers", "贴纸次数", _num(emote.get("sticker_count", 0)))
        add("emote.faces", "QQ 表情次数", _num(emote.get("qq_face_count", 0)))
        add("emote.emojis", "Emoji 次数", _num(emote.get("unicode_emoji_count", 0)))

    social = data("social.interactions")
    if social:
        part = social.get("partition") or {}
        add("social.interactions", "明确互动次数", _num(part.get("all", 0)))
        add("social.replies", "引用互动次数", _num(social.get("reply_edge_count", 0)))
        add("social.ats", "@ 互动次数", _num(social.get("at_edge_count", 0)))

    records = data("rec.records")
    if records:
        longest = records.get("longest_message") or {}
        burst = records.get("image_burst") or {}
        add("rec.longest_chars", "最长发言字数", _num(longest.get("char_count", 0)))
        add("rec.image_burst", "最长连续发图", _num(burst.get("max_consecutive_messages", 0)))
    silence = data("life.activity").get("longest_silence_hours")
    if silence is not None:
        add("rec.longest_silence", "最长静默小时数", _num(float(silence)))

    for prof in data("person.profiles").get("profiles") or []:
        mk = str(prof.get("member_key", ""))
        for field, label, text in (
            ("messages", "有效发言条数", _num(prof.get("valid_message_count", 0))),
            ("rank", "发言排名", _num(prof.get("rank", 0))),
            ("active_days", "活跃天数", _num(prof.get("active_days", 0))),
            ("streak", "最长连续发言天数", _num(prof.get("longest_streak_days", 0))),
            ("peak_hour", "最常发言小时", f"{int(prof.get('peak_hour', 0)):02d}:00"),
            ("night_share", "深夜发言占比", _pct(prof.get("night_share", 0))),
        ):
            add(member_stat_key(mk, field), label, text, mk)
    return out


def person_message_counts(metrics: Mapping[str, Any]) -> dict[str, int]:
    """Valid message count per non-bot member (the ≥30 gate for person sections)."""
    entry = metrics.get("person.profiles")
    data = (entry.get("data") if isinstance(entry, Mapping) else None) or {}
    return {
        str(p["member_key"]): int(p.get("valid_message_count", 0))
        for p in data.get("profiles") or []
        if not p.get("is_bot_confirmed")
    }


def resolve_stat_placeholders(
    text: str,
    values: Mapping[str, str],
    *,
    hidden_member_keys: Collection[str] = (),
) -> tuple[str, list[str], bool]:
    """Inject local numbers. Returns `(text, unknown_keys, used_hidden_member_stat)`."""
    missing: list[str] = []
    hidden = False

    def _replace(match: re.Match[str]) -> str:
        nonlocal hidden
        key = match.group(1)
        if member_of_stat(key) in hidden_member_keys:
            hidden = True
            return HIDDEN_STAT_TEXT
        if key not in values:
            missing.append(key)
            return ""
        return values[key]

    return STAT_PLACEHOLDER_RE.sub(_replace, text), missing, hidden
