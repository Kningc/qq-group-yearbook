"""Snapshot payload builder helper for StudioService (keeps services cleanly modular)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.contracts import ShareSafeBundle
from app.domain.entities import CanonicalMessage, Dataset, Group, PinnedHighlight
from app.domain.enums import ComputeStatus, ElementType, InteractionScope, SnapshotStatus
from app.domain.ids import MemberKey, MsgId, SnapshotId, make_member_key
from app.domain.recap_models import RecapPlan, RecapVersionPins, StoredSnapshotRecord
from app.governance.contact_scrub import scrub_accounts_in_text
from app.measure.context import MeasureFilter, resolve_timezone
from app.recap.freezer import (
    SNAPSHOT_METRIC_IDS,
    assemble_snapshot_payload,
    compute_dataset_scope_hash,
)
from app.services.events_media_service import EventsMediaService
from app.services.network_service import NetworkEvolutionService
from app.services.workbench_service import WorkbenchService
from app.storage.repos.datasets import SqliteDatasetRepository
from app.storage.repos.pins import SqlitePinRepository
from app.storage.repos.recap import SqliteRecapRepository


@dataclass(frozen=True)
class StudioMemberOption:
    """Workbench-only member selector mapping (kept outside ShareSafeBundle)."""

    member_key: str
    person_id: str
    display_name: str
    valid_message_count: int
    behavior_code: str | None


@dataclass(frozen=True)
class StudioPreviewResult:
    """Preview envelope combining plan metadata, redacted SceneBundle, & member selector."""

    plan: RecapPlan
    bundle: ShareSafeBundle
    member_options: list[StudioMemberOption]


def render_placeholder_quote(
    msg: CanonicalMessage,
    referenced_authors: dict[MsgId, MemberKey],
) -> str:
    """Render a sanitized quote using `{{member:key}}` placeholders for live privacy mapping."""
    parts: list[str] = []
    has_text = any(e.elem_type == ElementType.TEXT and e.text for e in msg.elements)
    for elem in msg.elements:
        if (elem.elem_type == ElementType.TEXT and elem.text) or (
            elem.elem_type == ElementType.MARKDOWN and not has_text and elem.text
        ):
            parts.append(elem.text)
        elif elem.elem_type == ElementType.AT:
            if elem.at_type == 1 or (elem.target_uid or "").lower() in {"all", "0"}:
                parts.append("@全体成员")
            else:
                tk = make_member_key(elem.target_uid, elem.target_uin)
                parts.append(f"@{{{{member:{tk}}}}}")
        elif elem.elem_type == ElementType.REPLY:
            ref_author = (
                referenced_authors.get(elem.referenced_msg_id)
                if elem.referenced_msg_id is not None
                else None
            )
            if ref_author is not None:
                parts.append(f"[回复 {{{{member:{ref_author}}}}}]")
            else:
                parts.append("[回复 未知成员]")
        elif elem.elem_type == ElementType.IMAGE:
            parts.append("[表情包]" if elem.sub_type == "sticker" else "[图片]")
        elif elem.elem_type == ElementType.FACE:
            parts.append("[表情]")
        elif elem.elem_type == ElementType.FORWARD:
            parts.append("[合并转发]")
    return " ".join(p for p in parts if p).strip()[:240]


QUOTE_TIME_FORMAT = "%m-%d %H:%M"
# Raised whenever the rules for writing `source` change; records of older rules are not trusted.
QUOTE_SOURCE_VERSION = 3


def quote_time_label(ts_ms: int, tz: ZoneInfo) -> str:
    """Minute-precision label stored next to every excerpt."""
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=tz).strftime(QUOTE_TIME_FORMAT)


def collect_member_account_tokens(members: list[Any]) -> tuple[str, ...]:
    """Accounts to scrub from excerpts, longest first."""
    tokens: set[str] = set()
    for m in members:
        for val in (getattr(m, "uid", None), getattr(m, "uin", None)):
            if isinstance(val, str) and len(val.strip()) >= 5:
                tokens.add(val.strip())
        mk = str(getattr(m, "member_key", ""))
        if ":" in mk:
            suffix = mk.split(":", 1)[1].strip()
            if len(suffix) >= 5:
                tokens.add(suffix)
    return tuple(sorted(tokens, key=lambda s: (-len(s), s)))


def quote_source(msg: CanonicalMessage, import_ids: Iterable[str]) -> dict[str, Any]:
    """Internal origin of an excerpt; the redactor never copies it into previews or exports."""
    return {
        "v": QUOTE_SOURCE_VERSION,
        "msg_id": str(msg.msg_id),
        "variant_hash": str(msg.variant_hash),
        "ts_ms": msg.ts_ms,
        "import_ids": sorted(import_ids),
    }


def build_pin_quotes(
    *,
    ds: Dataset,
    pins: Sequence[PinnedHighlight],
    valid_msgs: Sequence[CanonicalMessage],
    tokens: tuple[str, ...],
    tz: ZoneInfo,
    pin_repo: SqlitePinRepository,
) -> dict[str, list[dict[str, Any]]]:
    """Sanitized excerpts (at most four per pin) keyed by pin id."""
    msg_by_id = {m.msg_id: m for m in valid_msgs}
    ref_authors = {m.msg_id: m.member_key for m in valid_msgs}
    quoted = {
        p.pin_id: [msg_by_id[mid] for mid in p.quoted_msg_ids if mid in msg_by_id] for p in pins
    }
    sources = pin_repo.variant_imports(
        ds.group_id,
        ds.import_ids,
        {m.msg_id: str(m.variant_hash) for q in quoted.values() for m in q},
    )
    return {
        pin_id: [
            {
                "member_key": str(m.member_key),
                "ts_label": quote_time_label(m.ts_ms, tz),
                "text": scrub_accounts_in_text(render_placeholder_quote(m, ref_authors), tokens),
                "source": quote_source(m, sources.get(m.msg_id, ())),
            }
            for m in msgs
        ]
        for pin_id, msgs in quoted.items()
    }


def serialize_dataset_pins_with_quotes(
    *,
    ds: Dataset,
    timezone: str,
    dataset_repo: SqliteDatasetRepository,
    pin_repo: SqlitePinRepository,
) -> list[dict[str, Any]]:
    """Build sanitized pinned_items list with `{{member:key}}` & account-scrubbed quotes."""
    pins = pin_repo.list_pins(ds.dataset_id)
    if not pins:
        return []
    view = dataset_repo.open_view_for_dataset(ds)
    acct_tokens = collect_member_account_tokens(view.list_members())
    valid_msgs = [m for m in view.iter_messages() if m.is_valid]
    quotes = build_pin_quotes(
        ds=ds,
        pins=pins,
        valid_msgs=valid_msgs,
        tokens=acct_tokens,
        tz=resolve_timezone(timezone),
        pin_repo=pin_repo,
    )
    out: list[dict[str, Any]] = []
    for p in pins:
        out.append(
            {
                "pin_id": p.pin_id,
                "source_type": p.source_type,
                "title": scrub_accounts_in_text(p.title, acct_tokens),
                "summary": scrub_accounts_in_text(p.summary, acct_tokens),
                "start_ts_ms": p.start_ts_ms,
                "end_ts_ms": p.end_ts_ms,
                "quotes": quotes[p.pin_id],
            }
        )
    return out


def build_fresh_snapshot_payload(
    *,
    ds: Dataset,
    group: Group,
    timezone: str,
    interaction_scope: InteractionScope,
    dataset_repo: SqliteDatasetRepository,
    pin_repo: SqlitePinRepository,
    workbench: WorkbenchService,
    network: NetworkEvolutionService,
    events: EventsMediaService,
) -> dict[str, Any]:
    """Evaluate all Class-A metrics, composite insights, & pinned quotes for a fresh snapshot."""
    eff_filter = MeasureFilter(interaction_scope=interaction_scope, timezone=timezone)
    evaluated, _ = workbench.evaluate_metrics(
        ds.dataset_id,
        metric_ids=list(SNAPSHOT_METRIC_IDS),
        filters=eff_filter,
        include_local_assets=False,
    )
    metric_triples = {
        mid: (ev.spec.metric_class, ev.spec.evidence_tier.value, ev.result)
        for mid, ev in evaluated.items()
        if ev.compute_status == ComputeStatus.SUCCEEDED
    }

    view = dataset_repo.open_view_for_dataset(ds)
    members = view.list_members()
    valid_msgs = [m for m in view.iter_messages() if m.is_valid]

    evo_view = network.get_evolution(
        ds.dataset_id, interaction_scope=interaction_scope, timezone=timezone
    )
    ev_view = events.get_events(
        ds.dataset_id, interaction_scope=interaction_scope, timezone=timezone
    )
    hl_view = events.get_highlight_candidates(
        ds.dataset_id, interaction_scope=interaction_scope, timezone=timezone
    )

    tz = resolve_timezone(timezone)

    composite = {
        "evolution": {
            "availability": evo_view.evolution.availability.value,
            "granularity": evo_view.evolution.granularity,
            "touched_months": list(evo_view.evolution.touched_months),
            "complete_months": list(evo_view.evolution.complete_months),
        },
        "events": {
            "availability": ev_view.availability.value,
            "items": [
                {
                    "event_id": e.event_id,
                    "title": e.title,
                    "time_label": datetime.fromtimestamp(e.start_ts_ms / 1000.0, tz=tz).strftime(
                        "%Y-%m-%d %H:%M"
                    ),
                    "message_count": e.message_count,
                    "unique_speakers": e.unique_speakers,
                    "thread_count": e.parallel_thread_count,
                }
                for e in ev_view.events
            ],
        },
        "highlights": {
            "availability": hl_view.availability.value,
            "items": [
                {
                    "candidate_id": c.candidate_id,
                    "title": c.title,
                    "time_label": datetime.fromtimestamp(c.start_ts_ms / 1000.0, tz=tz).strftime(
                        "%Y-%m-%d %H:%M"
                    ),
                    "message_count": c.message_count,
                    "summary": (
                        f"{c.message_count} 条消息 · {c.unique_users} 人参与 · "
                        f"{' / '.join(c.trigger_reasons[:3])}"
                    ),
                    "score": c.score,
                }
                for c in hl_view.candidates
            ],
        },
    }

    pins = pin_repo.list_pins(ds.dataset_id)
    acct_tokens = collect_member_account_tokens(members)
    return assemble_snapshot_payload(
        group=group,
        timezone=timezone,
        metrics=metric_triples,
        members=members,
        valid_messages=valid_msgs,
        composite=composite,
        pins=pins,
        pinned_quotes_by_pin_id=build_pin_quotes(
            ds=ds, pins=pins, valid_msgs=valid_msgs, tokens=acct_tokens, tz=tz, pin_repo=pin_repo
        ),
    )


def editing_snapshot(
    snapshot_id: SnapshotId,
    ds: Dataset,
    pins: RecapVersionPins,
    payload: dict[str, Any],
    now_ms: int,
) -> StoredSnapshotRecord:
    """Snapshot record of an editing draft."""
    return StoredSnapshotRecord(
        snapshot_id=snapshot_id,
        group_id=ds.group_id,
        dataset_id=ds.dataset_id,
        status=SnapshotStatus.EDITING,
        version_pins=pins,
        payload=payload,
        source_imports_removed=False,
        created_at_ms=now_ms,
        updated_at_ms=now_ms,
    )


def plan_needs_new_pins(plan: RecapPlan, recap_repo: SqliteRecapRepository) -> bool:
    """True when the plan selects pins its snapshot has no excerpts for yet."""
    if not plan.pinned_ids or plan.snapshot_id is None:
        return False
    snap = recap_repo.get_snapshot(plan.snapshot_id)
    if snap is None:
        return False
    existing_ids = {str(p.get("pin_id")) for p in (snap.payload.get("pinned_items") or [])}
    return any(pid not in existing_ids for pid in plan.pinned_ids)


def plan_matches_dataset_scope(plan: RecapPlan, ds: Dataset) -> bool:
    """True when the dataset still has the imports and window the draft was built from."""
    pins = plan.version_pins
    return pins.dataset_scope_hash == compute_dataset_scope_hash(
        ds, timezone=pins.timezone, filter_preset=pins.filter_preset
    )


def snapshot_with_fresh_pins(
    *,
    plan: RecapPlan,
    snapshot: StoredSnapshotRecord,
    ds: Dataset,
    dataset_repo: SqliteDatasetRepository,
    pin_repo: SqlitePinRepository,
) -> StoredSnapshotRecord:
    """Copy of a snapshot holding the excerpts of all current pins."""
    fresh_pins = serialize_dataset_pins_with_quotes(
        ds=ds,
        timezone=plan.version_pins.timezone,
        dataset_repo=dataset_repo,
        pin_repo=pin_repo,
    )
    payload = {**snapshot.payload, "pinned_items": fresh_pins}
    return snapshot.model_copy(update={"payload": payload})


def refresh_snapshot_pins(
    *,
    plan: RecapPlan,
    ds: Dataset,
    now_ms: int,
    dataset_repo: SqliteDatasetRepository,
    pin_repo: SqlitePinRepository,
    recap_repo: SqliteRecapRepository,
) -> None:
    """Refresh `pinned_items` of an editing snapshot whose dataset scope has not changed."""
    snap = recap_repo.get_snapshot(plan.snapshot_id) if plan.snapshot_id is not None else None
    if snap is None:
        return
    fresh = snapshot_with_fresh_pins(
        plan=plan, snapshot=snap, ds=ds, dataset_repo=dataset_repo, pin_repo=pin_repo
    )
    recap_repo.save_snapshot(fresh.model_copy(update={"updated_at_ms": now_ms}))
