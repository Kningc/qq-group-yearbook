"""Plain-language dates, hours, and default copy for the report that group members read."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from app.domain.recap_models import RecapModuleConfig, RecapPlan

#: Default chapter title and subtitle per module id.
MODULE_COPY: dict[str, tuple[str, str]] = {
    "group-overview": ("我们聊了多少", "消息、人数，还有最能聊的群友"),
    "time-rhythm": ("什么时候最热闹", "一天、一周和这段日子里的起伏"),
    "topics-words": ("大家在聊什么", "被提到最多的词"),
    "memes-repeats": ("群梗与复读", "大家反复说的话，和一个接一个的复读"),
    "emotes-stickers": ("最爱用的表情", "发得最多的表情包和 emoji"),
    "social-network": ("谁和谁聊得最多", "按互相 @ 和引用回复的次数算"),
    "events-highlights": ("名场面", "收藏的片段和最热闹的几次聊天"),
    "group-records": ("群纪录", "这段时间里的各种之最"),
    "annual-comparison": ("这一年的起伏", "每个月发了多少消息"),
    "epilogue": ("写在最后", ""),
}

#: Default subtitles that stop being true once the user chooses the content.
PICKED_SUBTITLES: dict[str, str] = {
    "topics-words": "群里常说的词",
    "emotes-stickers": "群里常用的表情包和 emoji",
}

#: Label and `emote.overview` field of each kind of sticker or emoji.
EMOTE_KINDS: tuple[tuple[str, str], ...] = (
    ("表情包", "sticker_count"),
    ("QQ 自带表情", "qq_face_count"),
    ("商城表情", "market_face_count"),
    ("emoji", "unicode_emoji_count"),
)

STATUS_TEXT: dict[str, str] = {
    "沉寂重启": "安静过一阵，又回来了",
    "持续活跃": "一直都在",
    "后期加入": "后半段才开始说话",
    "前期活跃": "前半段说得更多",
    "间歇参与": "时不时冒个泡",
}

SEGMENT_TEXT: dict[str, str] = {
    "爆发期": "特别热闹",
    "平稳期": "平平稳稳",
    "沉寂期": "比较安静",
    "复兴期": "又热闹起来",
}


def spans_years(payload: Mapping[str, Any]) -> bool:
    """Whether a day needs its year spelled out to be unambiguous in this report."""
    first, last = str(payload.get("first_date") or ""), str(payload.get("last_date") or "")
    return first[:4] != last[:4]


def day_text(iso: Any, *, with_year: bool = False) -> str:
    """`2026-01-11` -> `1 月 11 日`; anything that is not a date reads as unknown."""
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return "日期不详"
    return f"{d.year} 年 {d.month} 月 {d.day} 日" if with_year else f"{d.month} 月 {d.day} 日"


def hour_text(hour: int) -> str:
    """`21` -> `晚上 9 点`. The report runtime has the same function in `text.ts`."""
    if hour < 6:
        return f"凌晨 {hour} 点"
    if hour < 9:
        return f"早上 {hour} 点"
    if hour < 12:
        return f"上午 {hour} 点"
    if hour == 12:
        return "中午 12 点"
    if hour < 18:
        return f"下午 {hour - 12} 点"
    return f"晚上 {hour - 12} 点"


def number_text(value: Any) -> str:
    """One decimal for small averages, none once the decimal stops meaning anything."""
    num = float(value or 0)
    return f"{num:,.0f}" if num >= 100 or num == int(num) else f"{num:,.1f}"


def quoted_terms(terms: Iterable[str]) -> str:
    """`「甲」「乙」和「丙」`."""
    quoted = [f"「{t}」" for t in terms]
    return "和".join(["".join(quoted[:-1]), quoted[-1]]) if len(quoted) > 1 else "".join(quoted)


def period_text(first: Any, last: Any, span_days: int, active_days: int) -> str:
    if not first or not last:
        return "这段时间没有聊天记录"
    start = day_text(first, with_year=True)
    if str(first) == str(last):
        return start
    end = day_text(last, with_year=str(first)[:4] != str(last)[:4])
    return f"{start} – {end}，共 {span_days} 天，其中 {active_days} 天有人说话"


def event_title(raw: str) -> str:
    """Turn a detected event's keyword title into a phrase; titles people typed stay as they are."""
    if raw.startswith("高峰讨论"):
        return "聊得正热闹"
    for prefix in ("热议事件：", "名场面："):
        if raw.startswith(prefix):
            words = [w.strip() for w in raw.removeprefix(prefix).split(" / ") if w.strip()]
            return f"聊起{'、'.join(words)}" if words else "聊得正热闹"
    return "聊得正热闹" if raw.startswith("名场面片段") else raw


def default_epilogue(group_name: str) -> str:
    return f"谢谢每一位在{group_name}说过话的人，我们接着聊。"


# Reports created before the plain-language rewrite stored these generated defaults.
_OLD_MODULE_COPY: dict[str, tuple[str, str]] = {
    "group-overview": ("核心总览", "六层计数漏斗、活跃人数与双口径日均"),
    "time-rhythm": ("时间节奏", "24×7 作息热力图、逐日曲线、高峰与节奏分段"),
    "topics-words": ("话题与热词兴衰", "高频热词、每千条提及率与话题波动"),
    "memes-repeats": ("群梗与复读接龙", "多人接龙、短梗、数字梗与接龙风云榜"),
    "emotes-stickers": ("表情与热门表情包墙", "四类表情总览与热门自定义贴纸墙"),
    "social-network": ("互动网络与核心搭档", "明确互动分区、社群与双向高频搭档"),
    "events-highlights": ("名场面与事件回放", "阶段高光时刻、钉选事件与记忆锚点"),
    "group-records": ("群纪录与趣味榜单", "最忙日/分钟、最长发言、连图与破冰榜"),
    "annual-comparison": ("跨年与年度同比", "全年十二月演进与跨年活跃度对比"),
    "epilogue": ("回顾结语", "属于这段群聊记忆的收官寄语"),
}
_OLD_BADGES = {
    "阶段 / 季度回顾": "阶段回顾",
    "月度阶段回顾": "月度回顾",
    "短期精华回顾": "近期回顾",
}
_OLD_SUBTITLE_RE = re.compile(
    r"^.+ · (?:共 (\d+) 个自然日年度志|(\d+) 天(?:阶段纪实|群聊月志|精华片段))$"
)
_OLD_EPILOGUE_RE = re.compile(
    r"^以上数据完全由本地离线记录统计生成，记录了 (.+) 在这段时间里的共同回响。$"
)


def default_subtitle(span_days: int, *, annual: bool = False) -> str:
    return "这一年，我们在群里说过的话" if annual else f"{span_days} 天里，我们在群里说过的话"


def _refresh_module(mod: RecapModuleConfig) -> RecapModuleConfig:
    old, new = _OLD_MODULE_COPY.get(mod.id), MODULE_COPY.get(mod.id)
    if old is None or new is None or (mod.title != old[0] and mod.subtitle != old[1]):
        return mod
    return mod.model_copy(
        update={
            "title": new[0] if mod.title == old[0] else mod.title,
            "subtitle": new[1] if mod.subtitle == old[1] else mod.subtitle,
        }
    )


def refresh_default_copy(plan: RecapPlan) -> RecapPlan:
    """Replace untouched old defaults in a stored plan; text the user edited never matches."""
    title = plan.title
    for old, new in _OLD_BADGES.items():
        if title.endswith(f" · {old}"):
            title = f"{title.removesuffix(old)}{new}"
    subtitle, epilogue = plan.subtitle, plan.epilogue
    if m := _OLD_SUBTITLE_RE.match(subtitle):
        subtitle = default_subtitle(int(m[1] or m[2]), annual=m[1] is not None)
    if m := _OLD_EPILOGUE_RE.match(epilogue):
        epilogue = default_epilogue(m[1])
    return plan.model_copy(
        update={
            "title": title,
            "subtitle": subtitle,
            "epilogue": epilogue,
            "modules": tuple(_refresh_module(m) for m in plan.modules),
        }
    )
