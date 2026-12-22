"""Single-pass aggregation of one comparison side (a period or a whole dataset)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.entities import CanonicalMessage, InteractionEdge
from app.domain.enums import ElementType
from app.measure.composition import classify_composition, is_sticker_only
from app.measure.domains.network_graph import compute_full_graph_metrics

Tokenizer = Callable[[str], list[str]]

COMPOSITION_KEYS: tuple[tuple[str, str], ...] = (
    ("text_only", "纯文字"),
    ("mixed_text_image", "图文混合"),
    ("photo_only", "纯图片"),
    ("sticker_only", "纯贴纸"),
    ("card_or_share", "卡片与分享"),
    ("forward", "合并转发"),
    ("media_av_file", "语音视频文件"),
    ("face_or_emote", "纯表情"),
    ("other", "其他"),
)


class LocalClock:
    """Minute-cached timestamp to `(local date, weekday, hour)` conversion."""

    def __init__(self, tz: ZoneInfo) -> None:
        self._tz = tz
        self._cache: dict[int, tuple[date, int, int]] = {}

    def parts(self, ts_ms: int) -> tuple[date, int, int]:
        bucket = ts_ms // 60_000
        hit = self._cache.get(bucket)
        if hit is None:
            dt = datetime.fromtimestamp(bucket * 60, tz=self._tz)
            hit = (dt.date(), dt.weekday(), dt.hour)
            self._cache[bucket] = hit
        return hit


@dataclass
class ScopeProfile:
    """Raw counters for one side; member-keyed counters never leave same-dataset services."""

    record_count: int = 0
    valid_count: int = 0
    recalled_count: int = 0
    system_count: int = 0
    analyzable_count: int = 0
    member_counts: Counter[str] = field(default_factory=Counter)
    member_first_ts: dict[str, int] = field(default_factory=dict)
    day_counts: Counter[date] = field(default_factory=Counter)
    hour_counts: list[int] = field(default_factory=lambda: [0] * 24)
    weekday_counts: list[int] = field(default_factory=lambda: [0] * 7)
    composition: Counter[str] = field(default_factory=Counter)
    photo_count: int = 0
    sticker_count: int = 0
    face_count: int = 0
    emoji_count: int = 0
    av_file_count: int = 0
    image_md5_known: int = 0
    reply_count: int = 0
    term_counts: Counter[str] = field(default_factory=Counter)
    term_first_ts: dict[str, int] = field(default_factory=dict)
    term_users: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    pair_weights: Counter[tuple[str, str]] = field(default_factory=Counter)
    pair_first_ts: dict[tuple[str, str], int] = field(default_factory=dict)
    interaction_total: int = 0
    reply_edge_count: int = 0
    network_summary: dict[str, Any] = field(default_factory=dict)
    network_nodes: list[dict[str, Any]] = field(default_factory=list)

    @property
    def active_days(self) -> int:
        return len(self.day_counts)

    @property
    def speaker_count(self) -> int:
        return len(self.member_counts)

    @property
    def image_count(self) -> int:
        return self.photo_count + self.sticker_count


def pair_key(a: str, b: str) -> tuple[str, str]:
    """Order-independent member pair key."""
    return (a, b) if a <= b else (b, a)


def build_profile(
    messages: Iterable[CanonicalMessage],
    edges: Sequence[InteractionEdge],
    *,
    clock: LocalClock,
    excluded_members: Collection[str] = (),
    tokenizer: Tokenizer | None = None,
) -> ScopeProfile:
    """Stream messages once; `excluded_members` implements the `human_only` speaker population."""
    p = ScopeProfile()
    edge_msg_ids = {str(e.msg_id) for e in edges}
    edge_ts: dict[str, int] = {}

    for m in messages:
        mk = str(m.member_key)
        if mk in excluded_members:
            continue
        p.record_count += 1
        p.recalled_count += m.is_recalled
        p.system_count += m.is_system
        if not m.is_valid:
            continue
        p.valid_count += 1
        if str(m.msg_id) in edge_msg_ids:
            edge_ts[str(m.msg_id)] = m.ts_ms
        p.member_counts[mk] += 1
        p.member_first_ts.setdefault(mk, m.ts_ms)
        day, weekday, hour = clock.parts(m.ts_ms)
        p.day_counts[day] += 1
        p.weekday_counts[weekday] += 1
        p.hour_counts[hour] += 1
        _add_content(p, m)
        if m.has_analyzable_text:
            p.analyzable_count += 1
            if tokenizer is not None:
                for term in set(tokenizer(m.clean_text)):
                    p.term_counts[term] += 1
                    p.term_first_ts.setdefault(term, m.ts_ms)
                    p.term_users[term].add(mk)

    p.interaction_total = len(edges)
    p.reply_edge_count = sum(1 for e in edges if e.via_reply)
    for e in edges:
        key = pair_key(str(e.from_member), str(e.to_member))
        p.pair_weights[key] += 1
        ts = edge_ts.get(str(e.msg_id))
        if ts is not None:
            p.pair_first_ts[key] = min(p.pair_first_ts.get(key, ts), ts)

    graph = compute_full_graph_metrics(sorted(p.member_counts), edges)
    p.network_summary = dict(graph["summary"])
    p.network_nodes = list(graph["nodes"])
    return p


def _add_content(p: ScopeProfile, m: CanonicalMessage) -> None:
    bucket = classify_composition(m)
    if bucket == "image_only":
        bucket = "sticker_only" if is_sticker_only(m) else "photo_only"
    p.composition[bucket] += 1
    p.emoji_count += len(m.emojis)
    p.reply_count += m.reply_to_msg_id is not None
    for e in m.elements:
        if e.elem_type == ElementType.IMAGE:
            if e.sub_type == "sticker":
                p.sticker_count += 1
            else:
                p.photo_count += 1
            p.image_md5_known += bool(e.md5)
        elif e.elem_type in (ElementType.FACE, ElementType.MARKET_FACE):
            p.face_count += 1
        elif e.elem_type in (ElementType.VIDEO, ElementType.AUDIO, ElementType.FILE):
            p.av_file_count += 1
