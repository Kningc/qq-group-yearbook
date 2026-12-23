"""Chooses which parts of a long record to read: short conversations around given messages."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence

from app.domain.entities import CanonicalMessage

#: A longer silence ends a conversation, so nothing beyond it is context.
BREAK_MS = 15 * 60_000


def spread_order(count: int) -> Iterator[int]:
    """0..count-1 so that any first few are spread evenly: the middle, the quarters, and so on."""
    seen: set[int] = set()
    denominator = 2
    while len(seen) < count:
        for numerator in range(1, denominator, 2):
            i = count * numerator // denominator
            if i not in seen:
                seen.add(i)
                yield i
        denominator *= 2
        if denominator > 4 * max(1, count):
            yield from (i for i in range(count) if i not in seen)
            return


def around(messages: Sequence[CanonicalMessage], at: int, *, before: int, after: int) -> range:
    """The conversation around one message, never across a long silence."""
    lo = hi = at
    while lo > 0 and at - lo < before and messages[lo].ts_ms - messages[lo - 1].ts_ms <= BREAK_MS:
        lo -= 1
    while (
        hi + 1 < len(messages)
        and hi - at < after
        and messages[hi + 1].ts_ms - messages[hi].ts_ms <= BREAK_MS
    ):
        hi += 1
    return range(lo, hi + 1)


def pick(
    messages: Sequence[CanonicalMessage],
    anchors: Sequence[int],
    cost: Callable[[int], int],
    *,
    room: int,
    before: int = 4,
    after: int = 5,
    most: int = 400,
) -> list[int]:
    """Whole short conversations around anchors spread over the record, until the room is used."""
    chosen: set[int] = set()
    spent = 0
    for i in spread_order(len(anchors)):
        window = [j for j in around(messages, anchors[i], before=before, after=after)]
        fresh = [j for j in window if j not in chosen]
        need = sum(cost(j) for j in fresh)
        if spent + need > room or len(chosen) + len(fresh) > most:
            continue
        chosen.update(fresh)
        spent += need
        if room - spent < 20:
            break
    return sorted(chosen)


def pick_span(
    messages: Sequence[CanonicalMessage],
    lo: int,
    hi: int,
    cost: Callable[[int], int],
    *,
    room: int,
) -> list[int]:
    """One conversation from beginning to end. If it is too long, its middle is thinned out."""
    span = list(range(lo, hi))
    if sum(cost(i) for i in span) <= room:
        return span
    ends = max(10, len(span) // 6)
    chosen: set[int] = set()
    spent = 0
    # The start and the end tell how it began and how it was settled.
    middle = span[ends : len(span) - ends]
    order = [*span[:ends], *reversed(span[len(span) - ends :])]
    blocks = [middle[i : i + 12] for i in range(0, len(middle), 12)]
    order += [i for b in spread_order(len(blocks)) for i in blocks[b]]
    for i in order:
        need = cost(i)
        if spent + need > room:
            continue
        chosen.add(i)
        spent += need
    return sorted(chosen)
