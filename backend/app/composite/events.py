"""Event Replay & Parallel Topics engine (ADR-003 §2.2).

Detects 15-minute message-density Z-score + active-speaker peaks, merges adjacent bursts,
runs `build_topic_relay` for parallel thread decomposition, and applies persisted user
overrides (`rename`, `split`, `merge`, `exclude_relay`).
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import zip_longest
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.entities import CanonicalMessage
from app.domain.enums import AvailabilityStatus
from app.measure.context import resolve_timezone
from app.nlp.relay import build_topic_relay

EVENT_WINDOW_MS = 900_000  # 15 minutes
EVENT_MIN_MSGS = 10
EVENT_MIN_USERS = 2
EVENT_MIN_ZSCORE = 1.8


@dataclass(frozen=True)
class EventOverrideInput:
    """Protocol-free override command passed from service layer."""

    action: str  # "rename" | "split" | "merge" | "exclude_relay"
    target_key: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class DetectedEvent:
    """One reconstructed group chat event with parallel discussion threads."""

    event_id: str
    title: str
    start_ts_ms: int
    end_ts_ms: int
    message_count: int
    unique_speakers: int
    peak_z_score: float
    max_reply_depth: int
    parallel_thread_count: int
    top_terms: list[str]
    threads: list[dict[str, Any]]
    relay_edges: list[dict[str, Any]]
    uncertain_msg_ids: list[str]
    core_msg_ids: list[str]
    all_msg_ids: list[str]
    is_user_edited: bool = False


@dataclass(frozen=True)
class EventReplayResult:
    availability: AvailabilityStatus
    events: list[DetectedEvent]
    diagnostic_reason: str | None = None


def spread_over_months(
    items: Sequence[tuple[int, float]], tz: ZoneInfo, *, limit: int
) -> list[int]:
    """Indexes of `(start_ts_ms, heat)` rows, best first, months taking turns.

    The hottest one of every month comes before the second one of any month, so a long record is
    never represented by its busiest season alone.
    """
    by_month: dict[str, list[int]] = defaultdict(list)
    for i, (ts, _heat) in enumerate(items):
        by_month[datetime.fromtimestamp(ts / 1000.0, tz=tz).strftime("%Y-%m")].append(i)
    ranked = [sorted(ids, key=lambda i: (-items[i][1], items[i][0])) for ids in by_month.values()]
    out: list[int] = []
    for turn in zip_longest(*ranked):
        found = [i for i in turn if i is not None]
        out.extend(sorted(found, key=lambda i: (-items[i][1], items[i][0])))
    return out[:limit]


def _build_event_from_slice(
    event_id: str,
    title: str,
    slice_msgs: list[CanonicalMessage],
    slice_tokens: list[list[str]],
    *,
    peak_z: float,
    excluded_edges: set[str],
    is_edited: bool,
) -> DetectedEvent:
    relay = build_topic_relay(slice_msgs, slice_tokens, excluded_edge_ids=excluded_edges)

    tf: Counter[str] = Counter()
    for toks in slice_tokens:
        tf.update(toks)
    top_terms = [t for t, _ in tf.most_common(8)]
    auto_title = title or (
        f"热议事件：{' / '.join(top_terms[:3])}" if top_terms else f"高峰讨论 ({len(slice_msgs)}条)"
    )

    threads_out = [
        {
            "thread_id": th.thread_id,
            "root_msg_id": th.root_msg_id,
            "msg_count": len(th.msg_ids),
            "msg_ids": list(th.msg_ids),
            "participants": list(th.participants),
            "top_terms": list(th.top_terms),
            "start_ts_ms": th.start_ts_ms,
            "end_ts_ms": th.end_ts_ms,
            "hard_edge_count": th.hard_edge_count,
            "soft_edge_count": th.soft_edge_count,
            "max_reply_depth": th.max_reply_depth,
        }
        for th in relay.threads
    ]
    edges_out = [
        {
            "edge_id": e.edge_id,
            "from_msg_id": e.from_msg_id,
            "to_msg_id": e.to_msg_id,
            "from_member": e.from_member,
            "to_member": e.to_member,
            "edge_kind": e.edge_kind,
            "evidence_tier": e.evidence_tier.value,
            "confidence": e.confidence,
            "time_delta_ms": e.time_delta_ms,
            "matched_terms": list(e.matched_terms),
        }
        for e in relay.edges
    ]

    # Core representative messages: thread roots + most replied-to messages
    replied_counts = Counter(e.to_msg_id for e in relay.edges)
    core_ids: list[str] = []
    for th in relay.threads[:4]:
        if th.root_msg_id not in core_ids:
            core_ids.append(th.root_msg_id)
    for mid, _ in replied_counts.most_common(6):
        if mid not in core_ids:
            core_ids.append(mid)
    if not core_ids and slice_msgs:
        core_ids = [str(m.msg_id) for m in slice_msgs[:5]]

    speakers = {str(m.member_key) for m in slice_msgs}
    return DetectedEvent(
        event_id=event_id,
        title=auto_title,
        start_ts_ms=slice_msgs[0].ts_ms,
        end_ts_ms=slice_msgs[-1].ts_ms,
        message_count=len(slice_msgs),
        unique_speakers=len(speakers),
        peak_z_score=round(peak_z, 2),
        max_reply_depth=relay.max_hard_reply_depth,
        parallel_thread_count=len(relay.threads),
        top_terms=top_terms,
        threads=threads_out,
        relay_edges=edges_out,
        uncertain_msg_ids=relay.uncertain_msg_ids,
        core_msg_ids=core_ids[:10],
        all_msg_ids=[str(m.msg_id) for m in slice_msgs],
        is_user_edited=is_edited,
    )


def detect_replay_events(
    valid_messages: Sequence[CanonicalMessage],
    tokens_per_msg: Sequence[Sequence[str]],
    *,
    overrides: Sequence[EventOverrideInput] = (),
    timezone: str = "Asia/Shanghai",
    max_events: int = 25,
) -> EventReplayResult:
    """Detect burst events in 15-min sliding windows, decompose parallel threads, apply edits."""
    if len(valid_messages) < EVENT_MIN_MSGS:
        return EventReplayResult(
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            events=[],
            diagnostic_reason=f"有效发言不足 {EVENT_MIN_MSGS} 条，无法生成事件回放",
        )

    tz = resolve_timezone(timezone)
    excluded_edges: set[str] = {ov.target_key for ov in overrides if ov.action == "exclude_relay"}

    # Bucket messages by 15-minute epochs
    buckets: dict[int, list[int]] = defaultdict(list)
    for idx, m in enumerate(valid_messages):
        buckets[m.ts_ms // EVENT_WINDOW_MS].append(idx)

    counts = [len(idxs) for idxs in buckets.values()]
    mean_c = sum(counts) / len(counts)
    var_c = sum((c - mean_c) ** 2 for c in counts) / len(counts)
    std_c = math.sqrt(var_c)

    # Identify qualifying peak buckets strictly by Z >= 1.8 (no forced uniform fallback)
    peak_epochs: list[tuple[int, float]] = []
    for ep, idxs in sorted(buckets.items()):
        c = len(idxs)
        users = {str(valid_messages[i].member_key) for i in idxs}
        if c < EVENT_MIN_MSGS or len(users) < EVENT_MIN_USERS:
            continue
        z = (c - mean_c) / std_c if std_c > 1e-6 else 0.0
        if z >= EVENT_MIN_ZSCORE:
            peak_epochs.append((ep, z))

    if not peak_epochs:
        return EventReplayResult(
            availability=AvailabilityStatus.INSUFFICIENT_SAMPLE,
            events=[],
            diagnostic_reason="暂无满足 Z ≥ 1.8 且单窗 ≥10 条、≥2 人参与的高峰讨论窗口",
        )

    # Merge adjacent/close peak buckets (gap <= 1 bucket = 15 min) tracking exact index slices
    merged_spans: list[dict[str, Any]] = []
    for ep, z in peak_epochs:
        idxs = buckets[ep]
        s_idx = idxs[0]
        e_idx = idxs[-1]
        if merged_spans and (ep - int(merged_spans[-1]["last_ep"])) <= 2:
            merged_spans[-1]["last_ep"] = ep
            merged_spans[-1]["end_idx"] = max(int(merged_spans[-1]["end_idx"]), e_idx)
            merged_spans[-1]["peak_z"] = max(float(merged_spans[-1]["peak_z"]), z)
        else:
            merged_spans.append(
                {
                    "first_ep": ep,
                    "last_ep": ep,
                    "start_idx": s_idx,
                    "end_idx": e_idx,
                    "peak_z": z,
                    "title": "",
                    "edited": False,
                }
            )

    span_records: list[dict[str, Any]] = []
    for sp in merged_spans:
        s_idx, e_idx = int(sp["start_idx"]), int(sp["end_idx"])
        s_ts, e_ts = valid_messages[s_idx].ts_ms, valid_messages[e_idx].ts_ms
        span_records.append(
            {
                "event_id": f"evt_{s_ts}_{e_ts}",
                "start_idx": s_idx,
                "end_idx": e_idx,
                "start_ts": s_ts,
                "end_ts": e_ts,
                "peak_z": float(sp["peak_z"]),
                "title": "",
                "edited": False,
            }
        )
    # Whatever the user edited stays, however quiet it was compared with the rest.
    touched = {ov.target_key for ov in overrides}
    touched |= {str(ov.payload.get("other_event_id") or "") for ov in overrides}
    kept = {i for i, r in enumerate(span_records) if r["event_id"] in touched}
    heat = [(int(r["start_ts"]), float(r["peak_z"])) for r in span_records]
    kept |= set(spread_over_months(heat, tz, limit=max_events))
    span_records = [r for i, r in enumerate(span_records) if i in kept]

    # Apply persisted user overrides in chronological order (rename / split / merge)
    for ov in overrides:
        if ov.action == "rename":
            new_title = str(ov.payload.get("title") or "").strip()
            if not new_title:
                continue
            for rec in span_records:
                if rec["event_id"] == ov.target_key:
                    rec["title"] = new_title
                    rec["edited"] = True
        elif ov.action == "split":
            raw_mid = ov.payload.get("split_msg_id")
            raw_ts = ov.payload.get("split_ts_ms")
            split_msg_id = (
                str(raw_mid).strip() if isinstance(raw_mid, str) and raw_mid.strip() else None
            )
            split_ts_int: int | None = None
            if split_msg_id is None:
                if isinstance(raw_ts, bool) or not isinstance(raw_ts, int):
                    continue
                split_ts_int = raw_ts

            next_list: list[dict[str, Any]] = []
            for rec in span_records:
                if rec["event_id"] != ov.target_key:
                    next_list.append(rec)
                    continue
                s_idx = int(rec["start_idx"])
                e_idx = int(rec["end_idx"])
                split_pos: int | None = None
                if split_msg_id is not None:
                    for pos in range(s_idx + 1, e_idx + 1):
                        if str(valid_messages[pos].msg_id) == split_msg_id:
                            split_pos = pos
                            break
                elif split_ts_int is not None:
                    for pos in range(s_idx + 1, e_idx + 1):
                        if valid_messages[pos].ts_ms >= split_ts_int:
                            if valid_messages[pos - 1].ts_ms < split_ts_int:
                                split_pos = pos
                            break
                if split_pos is not None and s_idx < split_pos <= e_idx:
                    l_s_idx, l_e_idx = s_idx, split_pos - 1
                    r_s_idx, r_e_idx = split_pos, e_idx
                    l_s, l_e = valid_messages[l_s_idx].ts_ms, valid_messages[l_e_idx].ts_ms
                    r_s, r_e = valid_messages[r_s_idx].ts_ms, valid_messages[r_e_idx].ts_ms
                    l_id = f"evt_{l_s}_{l_e}"
                    r_id = f"evt_{r_s}_{r_e}"
                    if l_id == r_id:
                        l_id = f"{l_id}_{valid_messages[l_s_idx].msg_id}"
                        r_id = f"{r_id}_{valid_messages[r_s_idx].msg_id}"
                    base_title = str(rec["title"] or "")
                    next_list.append(
                        {
                            "event_id": l_id,
                            "start_idx": l_s_idx,
                            "end_idx": l_e_idx,
                            "start_ts": l_s,
                            "end_ts": l_e,
                            "peak_z": rec["peak_z"],
                            "title": f"{base_title} (上半)" if base_title else "",
                            "edited": True,
                        }
                    )
                    next_list.append(
                        {
                            "event_id": r_id,
                            "start_idx": r_s_idx,
                            "end_idx": r_e_idx,
                            "start_ts": r_s,
                            "end_ts": r_e,
                            "peak_z": rec["peak_z"],
                            "title": f"{base_title} (下半)" if base_title else "",
                            "edited": True,
                        }
                    )
                else:
                    next_list.append(rec)
            span_records = next_list
        elif ov.action == "merge":
            other_id = str(ov.payload.get("other_event_id") or "")
            idx_a = next(
                (i for i, r in enumerate(span_records) if r["event_id"] == ov.target_key), None
            )
            idx_b = next((i for i, r in enumerate(span_records) if r["event_id"] == other_id), None)
            if idx_a is not None and idx_b is not None and idx_a != idx_b:
                ra, rb = span_records[idx_a], span_records[idx_b]
                m_s_idx = min(int(ra["start_idx"]), int(rb["start_idx"]))
                m_e_idx = max(int(ra["end_idx"]), int(rb["end_idx"]))
                m_start = valid_messages[m_s_idx].ts_ms
                m_end = valid_messages[m_e_idx].ts_ms
                merged_rec = {
                    "event_id": f"evt_{m_start}_{m_end}",
                    "start_idx": m_s_idx,
                    "end_idx": m_e_idx,
                    "start_ts": m_start,
                    "end_ts": m_end,
                    "peak_z": max(float(ra["peak_z"]), float(rb["peak_z"])),
                    "title": str(ov.payload.get("title") or ra["title"] or rb["title"] or ""),
                    "edited": True,
                }
                span_records = [
                    r for i, r in enumerate(span_records) if i not in {idx_a, idx_b}
                ] + [merged_rec]
                span_records.sort(key=lambda r: (int(r["start_idx"]), str(r["event_id"])))

    events: list[DetectedEvent] = []
    for rec in span_records:
        s_idx, e_idx = int(rec["start_idx"]), int(rec["end_idx"])
        s_msgs = list(valid_messages[s_idx : e_idx + 1])
        s_toks = [list(t) for t in tokens_per_msg[s_idx : e_idx + 1]]
        if not s_msgs:
            continue
        events.append(
            _build_event_from_slice(
                str(rec["event_id"]),
                str(rec["title"]),
                s_msgs,
                s_toks,
                peak_z=float(rec["peak_z"]),
                excluded_edges=excluded_edges,
                is_edited=bool(rec["edited"]),
            )
        )

    heat = [(e.start_ts_ms, e.peak_z_score) for e in events]
    ordered = [events[i] for i in spread_over_months(heat, tz, limit=len(events))]
    return EventReplayResult(availability=AvailabilityStatus.OK, events=ordered)
