"""Whole-conversation packer: drops entire fragments, never cuts one (ADR-005 §4)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from statistics import median
from typing import Any

from app.composite.events import DetectedEvent
from app.composite.highlights import HighlightCandidate
from app.composite.segmentation import detect_rhythm_segments
from app.domain.entities import CanonicalMessage

BLOCK_GAP_MS = 15 * 60 * 1000
MAX_BLOCK_MESSAGES = 80
BLOCKS_PER_CANDIDATE = 3
FRAGMENT_HEADER_TOKENS = 40
CONTEXT_QUOTA = 0.2  # share of the budget kept for rhythm anchors and ordinary days

KIND_LABELS = {
    "event": "事件回放",
    "highlight": "名场面",
    "echo": "复读与引用",
    "rhythm": "节奏分段",
    "ordinary": "普通日",
    "extra": "补充对话",
}
PRIMARY_KINDS = ("event", "highlight", "echo")


@dataclass(frozen=True)
class Block:
    """A run of consecutive messages `[start, end)` that forms one conversation."""

    start: int
    end: int
    tokens: int


@dataclass(frozen=True)
class Fragment:
    kind: str
    title: str
    block: Block
    msg_ids: tuple[str, ...]
    month: str
    start_ts_ms: int
    end_ts_ms: int


@dataclass(frozen=True)
class PackResult:
    fragments: list[Fragment]
    coverage: dict[str, Any]


@dataclass
class _Candidate:
    kind: str
    title: str
    block: Block


@dataclass
class _Budget:
    total: int
    spent: Counter[str] = field(default_factory=Counter)

    def used(self) -> int:
        return sum(self.spent.values())


def build_blocks(
    messages: Sequence[CanonicalMessage], costs: Sequence[int], max_block_tokens: int
) -> list[Block]:
    """Split at silences, then split oversized blocks at their longest internal pause."""
    blocks: list[Block] = []

    def _emit(start: int, end: int) -> None:
        stack = [(start, end)]
        while stack:
            lo, hi = stack.pop()
            tokens = sum(costs[lo:hi]) + FRAGMENT_HEADER_TOKENS
            if hi - lo > 1 and (hi - lo > MAX_BLOCK_MESSAGES or tokens > max_block_tokens):
                # Keep both sides substantial so one long block does not shed single lines.
                margin = max(1, (hi - lo) // 4)
                cut = max(
                    range(lo + margin, hi - margin + 1),
                    key=lambda i: (messages[i].ts_ms - messages[i - 1].ts_ms, -i),
                )
                stack.extend(((cut, hi), (lo, cut)))
            else:
                blocks.append(Block(lo, hi, tokens))

    start = 0
    for i in range(1, len(messages)):
        if messages[i].ts_ms - messages[i - 1].ts_ms > BLOCK_GAP_MS:
            _emit(start, i)
            start = i
    if messages:
        _emit(start, len(messages))
    return blocks


def _overlapping(
    blocks: Sequence[Block], messages: Sequence[CanonicalMessage], start_ts: int, end_ts: int
) -> list[Block]:
    hits = [
        (sum(1 for m in messages[b.start : b.end] if start_ts <= m.ts_ms <= end_ts), b)
        for b in blocks
        if messages[b.start].ts_ms <= end_ts and messages[b.end - 1].ts_ms >= start_ts
    ]
    hits.sort(key=lambda h: (-h[0], h[1].start))
    return [b for n, b in hits[:BLOCKS_PER_CANDIDATE] if n > 0]


def _spread_by_month(
    cands: Sequence[_Candidate], month_of: Callable[[Block], str]
) -> list[_Candidate]:
    """Round-robin over months, keeping rank order inside each, so no period is starved."""
    by_month: dict[str, list[_Candidate]] = defaultdict(list)
    for cand in cands:
        by_month[month_of(cand.block)].append(cand)
    out: list[_Candidate] = []
    queues = [by_month[m] for m in sorted(by_month)]
    for rank in range(max((len(q) for q in queues), default=0)):
        out.extend(q[rank] for q in queues if rank < len(q))
    return out


def _context_candidates(
    messages: Sequence[CanonicalMessage], blocks: Sequence[Block], tz: tzinfo
) -> list[_Candidate]:
    """Rhythm-segment anchors and one ordinary day per month as a baseline."""

    def day_of(b: Block) -> date:
        return datetime.fromtimestamp(messages[b.start].ts_ms / 1000, tz=tz).date()

    counts: Counter[date] = Counter(
        datetime.fromtimestamp(m.ts_ms / 1000, tz=tz).date() for m in messages
    )
    blocks_by_day: dict[date, list[Block]] = defaultdict(list)
    for b in blocks:
        blocks_by_day[day_of(b)].append(b)

    def biggest(day: date) -> Block | None:
        found = blocks_by_day.get(day)
        return max(found, key=lambda b: (b.end - b.start, -b.start)) if found else None

    def typical(days: Sequence[date]) -> date | None:
        usable = [d for d in days if d in blocks_by_day]
        if not usable:
            return None
        mid = median(counts[d] for d in usable)
        return min(usable, key=lambda d: (abs(counts[d] - mid), d))

    first, last = min(counts), max(counts)
    calendar = [
        {"date": d.isoformat(), "count": counts.get(d, 0)}
        for d in (first + timedelta(days=i) for i in range((last - first).days + 1))
    ]
    out: list[_Candidate] = []
    for seg in detect_rhythm_segments(calendar).segments:
        lo, hi = date.fromisoformat(seg.start_date), date.fromisoformat(seg.end_date)
        days = [d for d in counts if lo <= d <= hi]
        anchor = biggest(max(days, key=lambda d: (counts[d], d))) if days else None
        if anchor:
            title = f"{seg.label_zh} {seg.start_date} 至 {seg.end_date}"
            out.append(_Candidate("rhythm", title, anchor))
    months: dict[str, list[date]] = defaultdict(list)
    for d in counts:
        months[d.strftime("%Y-%m")].append(d)
    for month, days in sorted(months.items()):
        day = typical(days)
        block = biggest(day) if day else None
        if block and day:
            out.append(_Candidate("ordinary", f"{month} 的普通一天", block))
    return out


def pack_fragments(
    messages: Sequence[CanonicalMessage],
    costs: Sequence[int],
    *,
    events: Sequence[DetectedEvent],
    highlights: Sequence[HighlightCandidate],
    tz: tzinfo,
    max_total_tokens: int,
    max_block_tokens: int,
) -> PackResult:
    """Choose complete conversation blocks by priority until the budget is used."""
    if not messages:
        return PackResult([], measure_coverage(messages, [], dropped=0, tz=tz))
    blocks = build_blocks(messages, costs, max_block_tokens)

    def month_of(b: Block) -> str:
        return datetime.fromtimestamp(messages[b.start].ts_ms / 1000, tz=tz).strftime("%Y-%m")

    tiers: dict[str, list[_Candidate]] = {k: [] for k in KIND_LABELS}
    for ev in events:
        for b in _overlapping(blocks, messages, ev.start_ts_ms, ev.end_ts_ms):
            tiers["event"].append(_Candidate("event", ev.title, b))
    for rank, hl in enumerate(highlights):
        echo = hl.max_repeat_chain >= 3 or hl.max_reply_depth >= 2
        if rank >= 20 and not echo:
            continue
        kind = "highlight" if rank < 20 else "echo"
        for b in _overlapping(blocks, messages, hl.start_ts_ms, hl.end_ts_ms):
            tiers[kind].append(_Candidate(kind, hl.title, b))
    for cand in _context_candidates(messages, blocks, tz):
        tiers[cand.kind].append(cand)

    primary = [c for k in PRIMARY_KINDS for c in _spread_by_month(tiers[k], month_of)]
    context = [*tiers["rhythm"], *tiers["ordinary"]]
    chosen: dict[Block, _Candidate] = {}
    skipped: set[Block] = set()
    budget = _Budget(max_total_tokens)

    def take(cands: Sequence[_Candidate], limit: float) -> None:
        for cand in cands:
            b = cand.block
            if b in chosen:
                continue
            if budget.used() + b.tokens > limit:
                skipped.add(b)
                continue
            chosen[b] = cand
            skipped.discard(b)
            budget.spent[cand.kind] += b.tokens

    take(primary, max_total_tokens * (1 - CONTEXT_QUOTA))
    take(context, max_total_tokens)
    take(primary, max_total_tokens)  # whatever the context tiers left over
    rest = [b for b in blocks if b not in chosen and b not in skipped]
    rest.sort(key=lambda b: (b.start - b.end, b.start))
    extra = [_Candidate("extra", "补充对话", b) for b in rest]
    take(_spread_by_month(extra, month_of), max_total_tokens)

    skipped -= set(rest)  # filler blocks were never promised, so they do not count as dropped
    fragments = [
        Fragment(
            kind=c.kind,
            title=c.title,
            block=b,
            msg_ids=tuple(str(m.msg_id) for m in messages[b.start : b.end]),
            month=month_of(b),
            start_ts_ms=messages[b.start].ts_ms,
            end_ts_ms=messages[b.end - 1].ts_ms,
        )
        for b, c in chosen.items()
    ]
    return PackResult(fragments, measure_coverage(messages, fragments, dropped=len(skipped), tz=tz))


def measure_coverage(
    messages: Sequence[CanonicalMessage],
    fragments: Sequence[Fragment],
    *,
    dropped: int,
    tz: tzinfo,
) -> dict[str, Any]:
    """Exact reading coverage against every valid message in scope."""
    read = {i for f in fragments for i in range(f.block.start, f.block.end)}

    def days(indexes: Sequence[int]) -> int:
        return len(
            {datetime.fromtimestamp(messages[i].ts_ms / 1000, tz=tz).date() for i in indexes}
        )

    kinds = Counter(f.kind for f in fragments)
    return {
        "total_messages": len(messages),
        "read_messages": len(read),
        "coverage_ratio": round(len(read) / len(messages), 6) if messages else 0.0,
        "total_days": days(range(len(messages))),
        "read_days": days(sorted(read)),
        "fragments": len(fragments),
        "dropped_fragments": dropped,
        "by_kind": {KIND_LABELS[k]: kinds[k] for k in KIND_LABELS if kinds[k]},
    }


def split_batches(
    fragments: Sequence[Fragment], *, max_batch_tokens: int, max_batches: int
) -> tuple[list[list[Fragment]], int]:
    """Fill batches in time order. Returns the batches and how many fragments did not fit."""
    kept = sorted(fragments, key=lambda f: f.block.start)
    order = {b.block: i for i, b in enumerate(fragments)}  # selection order = priority
    lost = 0

    def fill(by_month: bool) -> list[list[Fragment]]:
        out: list[list[Fragment]] = []
        used = 0
        for f in kept:
            new_month = by_month and out and out[-1][-1].month != f.month
            if not out or new_month or used + f.block.tokens > max_batch_tokens:
                out.append([])
                used = 0
            out[-1].append(f)
            used += f.block.tokens
        return out

    while kept:
        monthly = fill(by_month=True)
        if len(monthly) <= max_batches:
            return monthly, lost
        dense = fill(by_month=False)
        if len(dense) <= max_batches:
            return dense, lost
        kept.remove(max(kept, key=lambda f: order[f.block]))
        lost += 1
    return [], lost


def select_window(
    messages: Sequence[CanonicalMessage],
    costs: Sequence[int],
    wanted: Mapping[str, float],
    *,
    min_messages: int,
    max_messages: int,
    max_tokens: int,
) -> list[int]:
    """Indexes of whole blocks around the wanted messages, for on-demand interpretation.

    Blocks with the most wanted messages come first; while there is room, neighbouring blocks
    are added until `min_messages` of context is reached.
    """
    blocks = build_blocks(messages, costs, max_tokens)
    scores = [sum(wanted.get(str(m.msg_id), 0) for m in messages[b.start : b.end]) for b in blocks]
    picked: set[int] = set()
    count = tokens = 0

    def add(i: int) -> bool:
        nonlocal count, tokens
        b = blocks[i]
        if i in picked or count + b.end - b.start > max_messages or tokens + b.tokens > max_tokens:
            return False
        picked.add(i)
        count += b.end - b.start
        tokens += b.tokens
        return True

    for i in sorted(range(len(blocks)), key=lambda i: (-scores[i], i)):
        if scores[i] > 0:
            add(i)
    seeds = sorted(picked)
    for distance in range(1, len(blocks)):
        if count >= min_messages or not seeds:
            break
        for i in seeds:
            for j in (i - distance, i + distance):
                if count < min_messages and 0 <= j < len(blocks):
                    add(j)
    return [k for i in sorted(picked) for k in range(blocks[i].start, blocks[i].end)]
