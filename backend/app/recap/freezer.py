"""Snapshot freezer: 9-item version pins, Class-A payload assembly, and sync/freeze guards."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.entities import (
    CanonicalMessage,
    Dataset,
    Group,
    MemberProfile,
    PinnedHighlight,
)
from app.domain.enums import ElementType, MetricClass, SnapshotStatus
from app.domain.errors import FrozenPlanError
from app.domain.ids import SnapshotId
from app.domain.metrics import MetricResult
from app.domain.recap_models import (
    RecapAiContent,
    RecapModuleConfig,
    RecapPlan,
    RecapVersionPins,
    StoredSnapshotRecord,
)

RECAP_ALGORITHM_VERSION = "5.4.0"

# Stickers and emojis kept per member, so that the user has something to choose from.
PERSONAL_CANDIDATES = 18

# Class-A fact metrics persisted inside AnalysisSnapshot (strictly excludes `qa.*` diagnostics)
SNAPSHOT_METRIC_IDS: tuple[str, ...] = (
    "group.overview",
    "time.rhythm",
    "time.daily",
    "time.segmentation",
    "life.activity",
    "life.trajectory",
    "msg.structure",
    "msg.latency",
    "rec.records",
    "social.interactions",
    "social.network",
    "word.overview",
    "word.habit",
    "topic.trends",
    "meme.overview",
    "emote.overview",
    "media.overview",
    "person.profiles",
    "play.behavior_card",
)


def compute_dataset_scope_hash(
    dataset: Dataset,
    *,
    timezone: str,
    filter_preset: Mapping[str, Any],
) -> str:
    """Deterministic SHA-256 fingerprint of logical dataset scope & active filter preset."""
    canonical = {
        "group_id": str(dataset.group_id),
        "dataset_id": str(dataset.dataset_id),
        "import_ids": sorted(str(i) for i in dataset.import_ids),
        "start_ts_ms": dataset.start_ts_ms,
        "end_ts_ms": dataset.end_ts_ms,
        "timezone": timezone,
        "filter_preset": dict(filter_preset),
    }
    raw = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def compute_ai_artifact_version(
    modules: Sequence[RecapModuleConfig], ai_content: RecapAiContent | None = None
) -> str:
    """Fingerprint of handwritten copy, attached AI sections, and their display switches."""
    ai_slots: dict[str, Any] = {m.id: m.ai_copy for m in modules if m.ai_copy.strip()}
    if ai_content is not None and ai_content.sections:
        ai_slots["__ai_content__"] = ai_content.model_dump(mode="json")
    if not ai_slots:
        return "none"
    raw = json.dumps(ai_slots, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return f"ai-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


def build_version_pins(
    *,
    group: Group,
    dataset: Dataset,
    timezone: str,
    filter_preset: Mapping[str, Any],
    theme_id: str,
    plan_version: int,
    ai_artifact_version: str = "none",
) -> RecapVersionPins:
    """Construct the exact 9-item version fingerprint stored with every report snapshot."""
    scope_hash = compute_dataset_scope_hash(dataset, timezone=timezone, filter_preset=filter_preset)
    return RecapVersionPins(
        dataset_scope_hash=scope_hash,
        import_ids=tuple(sorted(str(i) for i in dataset.import_ids)),
        algorithm_version=RECAP_ALGORITHM_VERSION,
        lexicon_version=group.lexicon_version,
        bot_roster_version=group.bot_roster_version,
        timezone=timezone,
        filter_preset=dict(filter_preset),
        ai_artifact_version=ai_artifact_version,
        theme_plan_version=f"{theme_id}@v{plan_version}",
    )


def _most_used(counts: Counter[str], limit: int) -> list[tuple[str, int]]:
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]


def _compute_personal_raw_breakdown(
    valid_messages: Sequence[CanonicalMessage],
    timezone: str,
) -> dict[str, dict[str, Any]]:
    """Precompute per-member hourly rhythm, top stickers (MD5), top emojis & faces (no names!)."""
    try:
        tz = ZoneInfo(timezone)
    except Exception:
        tz = ZoneInfo("Asia/Shanghai")

    hourly: dict[str, list[int]] = defaultdict(lambda: [0] * 24)
    stickers: dict[str, Counter[str]] = defaultdict(Counter)
    emojis: dict[str, Counter[str]] = defaultdict(Counter)
    faces: dict[str, Counter[str]] = defaultdict(Counter)

    for m in valid_messages:
        mk = str(m.member_key)
        dt = datetime.fromtimestamp(m.ts_ms / 1000.0, tz=tz)
        hourly[mk][dt.hour] += 1
        for e in m.elements:
            if e.elem_type == ElementType.IMAGE and e.sub_type == "sticker" and e.md5:
                stickers[mk][e.md5.lower()] += 1
            elif e.elem_type == ElementType.FACE and e.face_id:
                faces[mk][str(e.face_id)] += 1
        for cluster in m.emojis:
            emojis[mk][cluster] += 1

    out: dict[str, dict[str, Any]] = {}
    for mk in sorted(hourly.keys()):
        out[mk] = {
            "hourly": hourly[mk],
            "top_stickers": [
                {"md5": md5, "count": cnt}
                for md5, cnt in sorted(stickers[mk].items(), key=lambda kv: (-kv[1], kv[0]))[
                    :PERSONAL_CANDIDATES
                ]
            ],
            "top_emojis": [
                {"cluster": cl, "count": cnt}
                for cl, cnt in sorted(emojis[mk].items(), key=lambda kv: (-kv[1], kv[0]))[
                    :PERSONAL_CANDIDATES
                ]
            ],
            "top_faces": [{"face_id": fid, "count": cnt} for fid, cnt in _most_used(faces[mk], 8)],
        }
    return out


def _serialize_safe_member_directory(members: Sequence[MemberProfile]) -> dict[str, dict[str, Any]]:
    """Persist fallback member display directory strictly omitting remark, uid, and uin."""
    return {
        str(m.member_key): {
            "member_seq": m.member_seq,
            "latest_group_card": m.latest_group_card,
            "latest_nickname": m.latest_nickname,
            "latest_title": m.latest_title,
            "custom_display_name": m.custom_display_name,
            "hide_in_share": m.hide_in_share,
            "is_bot_confirmed": m.is_bot_confirmed,
        }
        for m in members
    }


def assemble_snapshot_payload(
    *,
    group: Group,
    timezone: str,
    metrics: Mapping[str, tuple[MetricClass, str, MetricResult[Any]]],
    members: Sequence[MemberProfile],
    valid_messages: Sequence[CanonicalMessage],
    composite: Mapping[str, Any],
    pins: Sequence[PinnedHighlight],
    pinned_quotes_by_pin_id: Mapping[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Assemble pure Class-A fact snapshot payload (strictly zero remark/uid/uin/host paths)."""
    serialized_metrics: dict[str, Any] = {}
    for mid, (m_class, ev_tier, res) in metrics.items():
        if m_class != MetricClass.FACT or mid.startswith("qa."):
            continue
        serialized_metrics[mid] = {
            "availability": res.availability.value,
            "evidence_tier": ev_tier,
            "data": res.data,
            "denominators": res.denominators,
            "diagnostic_reason": res.diagnostic_reason,
        }

    ov_data = (serialized_metrics.get("group.overview") or {}).get("data") or {}
    evo_data = composite.get("evolution") or {}
    touched_months = list(evo_data.get("touched_months") or [])
    complete_months = list(evo_data.get("complete_months") or [])

    # Fallback month computation from time.rhythm if evolution did not populate touched_months
    if not touched_months:
        rhythm_data = (serialized_metrics.get("time.rhythm") or {}).get("data") or {}
        touched_months = [str(row["month"]) for row in (rhythm_data.get("monthly") or [])]

    serialized_pins: list[dict[str, Any]] = []
    for p in pins:
        serialized_pins.append(
            {
                "pin_id": p.pin_id,
                "source_type": p.source_type,
                "title": p.title,
                "summary": p.summary,
                "start_ts_ms": p.start_ts_ms,
                "end_ts_ms": p.end_ts_ms,
                "quotes": list(pinned_quotes_by_pin_id.get(p.pin_id, [])),
            }
        )

    return {
        "schema_version": "3.0.0",
        "group_name": group.group_name,
        "timezone": timezone,
        "first_date": ov_data.get("first_date"),
        "last_date": ov_data.get("last_date"),
        "span_calendar_days": int(ov_data.get("span_calendar_days", 0)),
        "active_days": int(ov_data.get("active_days", 0)),
        "touched_months": touched_months,
        "complete_months": complete_months,
        "metrics": serialized_metrics,
        "composite": dict(composite),
        "pinned_items": serialized_pins,
        "member_directory": _serialize_safe_member_directory(members),
        "personal_raw": _compute_personal_raw_breakdown(valid_messages, timezone),
    }


def freeze_plan_and_snapshot(
    plan: RecapPlan,
    snapshot: StoredSnapshotRecord,
    *,
    now_ms: int,
) -> tuple[RecapPlan, StoredSnapshotRecord]:
    """Transition an editing plan & snapshot to immutable frozen status with finalized 9 pins."""
    if plan.status == SnapshotStatus.FROZEN:
        raise FrozenPlanError("该回顾报告已处于冻结状态，无需重复冻结")

    ai_ver = compute_ai_artifact_version(plan.modules, plan.ai_content)
    final_pins = plan.version_pins.model_copy(
        update={
            "ai_artifact_version": ai_ver,
            "theme_plan_version": f"{plan.theme_id}@v{plan.plan_version}",
        }
    )

    frozen_snap = StoredSnapshotRecord(
        snapshot_id=SnapshotId(f"snap_frozen_{plan.plan_id}"),
        group_id=plan.group_id,
        dataset_id=plan.dataset_id,
        status=SnapshotStatus.FROZEN,
        version_pins=final_pins,
        payload=snapshot.payload,
        source_imports_removed=snapshot.source_imports_removed or plan.source_imports_removed,
        created_at_ms=now_ms,
        updated_at_ms=now_ms,
    )
    frozen_plan = plan.model_copy(
        update={
            "snapshot_id": frozen_snap.snapshot_id,
            "status": SnapshotStatus.FROZEN,
            "version_pins": final_pins,
            "updated_at_ms": now_ms,
            "frozen_at_ms": now_ms,
        }
    )
    return frozen_plan, frozen_snap


def verify_source_imports_removed(
    version_pins: RecapVersionPins,
    live_committed_import_ids: set[str],
    *,
    stored_flag: bool = False,
) -> bool:
    """Return True if any import pinned by this plan/snapshot has been deleted."""
    if stored_flag:
        return True
    if not version_pins.import_ids:
        return False
    return any(imp_id not in live_committed_import_ids for imp_id in version_pins.import_ids)
