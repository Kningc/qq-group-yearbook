"""M4: multi-import history, export-time trust, change attribution, cross-group isolation."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Any

import pytest
from app.composite.attribution import decompose_member_change
from app.composite.period_profile import LocalClock
from app.composite.variant_diff import categorize, diff_variants
from app.config import AppConfig
from app.container import AppContainer, build_container
from app.domain.entities import PinnedHighlight
from app.domain.enums import InteractionScope
from app.domain.ids import DatasetId, MsgId
from app.main import create_app
from app.measure.context import MeasureFilter, resolve_timezone
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import (
    make_chat_info,
    make_message,
    make_metadata,
    make_sender,
    write_chunked_export,
)

CANARY = "REMARK_CANARY_私密备注"
DAY = 86_400_000
BASE = 1_760_025_600_000  # 2025-10-10 00:00 Asia/Shanghai
T_A = "2025-11-01T10:00:00+08:00"
T_B = "2025-11-20T10:00:00+08:00"
MD5_SHARED = "a" * 32
MD5_STICKER = "b" * 32


def _text(value: str) -> dict[str, Any]:
    return {"type": "text", "data": {"text": value}}


def _reply(ref: str | None) -> dict[str, Any]:
    return {"type": "reply", "data": {"referencedMessageId": ref} if ref else {}}


def _at(uid: str) -> dict[str, Any]:
    return {"type": "at", "data": {"atType": 2, "uid": uid, "name": CANARY}}


def _image(md5: str, path: str, sub: str = "photo") -> dict[str, Any]:
    return {"type": "image", "data": {"md5": md5, "subType": sub, "localPath": path}}


def _sender(uid: str, card: str, **kw: Any) -> dict[str, Any]:
    return make_sender(uid, group_card=card, nickname=f"{card}昵称", remark=CANARY, **kw)


def _export_a() -> list[dict[str, Any]]:
    u1, u2 = _sender("u_1", "甲"), _sender("u_2", "乙")
    u3 = _sender("u_3", "旧名片", title="旧头衔")
    return [
        make_message(
            "1001", seq="1", ts_ms=BASE + 1000, sender=u1, elements=[_text("稍后撤回的话")]
        ),
        make_message(
            "1002", seq="2", ts_ms=BASE + 2000, sender=u2, elements=[_image(MD5_SHARED, "a/x.jpg")]
        ),
        make_message(
            "1003",
            seq="3",
            ts_ms=BASE + 3000,
            sender=u2,
            elements=[_reply(None), _text("同意这个")],
        ),
        make_message("1004", seq="4", ts_ms=BASE + 4000, sender=u3, elements=[_text("名片会变化")]),
        make_message(
            "1005",
            seq="5",
            ts_ms=BASE + 5000,
            sender=u1,
            elements=[_reply("1004"), _text("仅在甲")],
        ),
    ]


def _export_b() -> list[dict[str, Any]]:
    u1, u2 = _sender("u_1", "甲"), _sender("u_2", "乙")
    u3 = _sender("u_3", "新名片", title="新头衔")
    return [
        make_message("1001", seq="1", ts_ms=BASE + 1000, sender=u1, elements=[], recalled=True),
        make_message(
            "1002", seq="2", ts_ms=BASE + 2000, sender=u2, elements=[_image(MD5_SHARED, "b/y.jpg")]
        ),
        make_message(
            "1003",
            seq="3",
            ts_ms=BASE + 3000,
            sender=u2,
            elements=[_reply("1004"), _text("同意这个")],
        ),
        make_message("1004", seq="4", ts_ms=BASE + 4000, sender=u3, elements=[_text("名片会变化")]),
        make_message(
            "1006",
            seq="6",
            ts_ms=BASE + 6000,
            sender=_sender("u_4", "丁"),
            elements=[_text("仅在乙")],
        ),
    ]


def _write_pair(tmp: Path, *, declared: bool = True) -> tuple[Path, Path]:
    def meta(value: str) -> dict[str, Any] | None:
        return make_metadata({"exportedAt": value}) if declared else None

    dir_a = write_chunked_export(
        tmp / "export_A",
        _export_a(),
        metadata=meta(T_A),
        chat_info=make_chat_info(name="旧群名"),
        resources={"a/x.jpg": b"IMG"},
    )
    dir_b = write_chunked_export(
        tmp / "export_B",
        _export_b(),
        metadata=meta(T_B),
        chat_info=make_chat_info(name="新群名"),
        resources={"b/y.jpg": b"IMG"},
    )
    return dir_a, dir_b


def _snapshot(c: AppContainer, dataset_id: DatasetId) -> dict[str, Any]:
    """Every read surface of one dataset with storage-assigned ids normalized away."""
    ds = c.dataset_repo.get_dataset(dataset_id)
    assert ds is not None
    replace = {str(dataset_id): "DS", str(ds.group_id): "GRP"}
    replace.update({str(i): f"IMP{n}" for n, i in enumerate(ds.import_ids)})
    out: dict[str, Any] = {}
    summary = c.import_service.get_dataset_summary(dataset_id)
    out["counts"] = summary.counts.model_dump()
    out["interactions"] = summary.interaction_counts
    out["members"] = [str(m) for m in summary.members]
    out["messages"] = [str(m) for m in c.import_service.list_dataset_messages(dataset_id)]
    for scope in (InteractionScope.ALL, InteractionScope.HUMAN_ONLY, InteractionScope.BOT_HUMAN):
        ev, members = c.workbench_service.evaluate_metrics(
            dataset_id,
            filters=MeasureFilter(interaction_scope=scope, timezone="Asia/Shanghai"),
        )
        out[f"metrics:{scope.value}"] = {k: v.result.model_dump(mode="json") for k, v in ev.items()}
        out[f"metric_members:{scope.value}"] = sorted(str(m) for m in members.values())
        net = c.network_service.get_network(dataset_id, interaction_scope=scope)
        out[f"network:{scope.value}"] = str(net)
    out["evolution"] = str(c.network_service.get_evolution(dataset_id))
    for q in ("", "撤回", "同意", "仅在", "名片"):
        res = c.workbench_service.search_dataset(dataset_id, query=q, include_invalid=True)
        out[f"search:{q}"] = (res.total, [str(i) for i in res.items])
    out["context"] = str(c.workbench_service.get_message_context(dataset_id, MsgId("1003")))
    hist = c.history_service.get_history(dataset_id)
    out["history"] = (str(hist.breakdown), hist.conflict_message_count)
    text = json.dumps(out, ensure_ascii=False, sort_keys=True, default=str)
    for real, alias in replace.items():
        text = text.replace(real, alias)
    result: dict[str, Any] = json.loads(text)
    return result


def _dump_storage(c: AppContainer) -> dict[str, list[tuple[Any, ...]]]:
    """Physical rows of every import-derived table without storage-assigned id columns."""
    skip = {"group_id", "import_id", "first_import_id", "doc_id", "dataset_id"}
    tables = (
        "messages",
        "message_variants",
        "message_sources",
        "message_elements",
        "message_at_targets",
        "interactions",
        "search_variant_docs",
        "members",
        "member_import_profiles",
        "member_observations",
        "local_assets",
    )
    dump: dict[str, list[tuple[Any, ...]]] = {}
    with c.db.read_connection() as conn:
        for t in tables:
            cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({t})")]
            keep = ", ".join(col for col in cols if col not in skip)
            rows = [tuple(r) for r in conn.execute(f"SELECT {keep} FROM {t}")]
            # Payload blobs embed the storage-assigned group id; hashes already cover content.
            dump[t] = sorted(
                (tuple(v for v in row if not isinstance(v, bytes)) for row in rows), key=repr
            )
    return dump


# ---- 1. merge, four difference categories, isolation, and lossless rollback -------------------


def test_m4_same_group_merge_isolation_and_lossless_delete(tmp_path: Path) -> None:
    dir_a, dir_b = _write_pair(tmp_path)
    alone_a = build_container(AppConfig(data_dir=tmp_path / "alone_a"))
    ra0 = alone_a.import_service.import_source(str(dir_a))
    alone_b = build_container(AppConfig(data_dir=tmp_path / "alone_b"))
    rb0 = alone_b.import_service.import_source(str(dir_b))
    base_a, base_b = (
        _snapshot(alone_a, ra0.dataset.dataset_id),
        _snapshot(alone_b, rb0.dataset.dataset_id),
    )
    storage_a = _dump_storage(alone_a)

    c = build_container(AppConfig(data_dir=tmp_path / "joint"))
    ra = c.import_service.import_source(str(dir_a))
    rb = c.import_service.import_source(str(dir_b))
    imp_a, imp_b = ra.import_record.import_id, rb.import_record.import_id

    # Viewing A or B alone is identical to importing it alone, for every read surface.
    assert _snapshot(c, ra.dataset.dataset_id) == base_a
    assert _snapshot(c, rb.dataset.dataset_id) == base_b

    preview = c.history_service.preview_merge(ra.group.group_id, [imp_a, imp_b, imp_a])
    merged = c.import_service.create_dataset(ra.group.group_id, "合并", [imp_a, imp_b, imp_a])
    assert merged.import_ids == (imp_a, imp_b)
    hist = c.history_service.get_history(merged.dataset_id)
    assert hist.counts == preview.counts and hist.breakdown == preview.breakdown
    assert (
        hist.counts.input_record_count,
        hist.counts.parsed_record_count,
        hist.counts.duplicate_record_count,
        hist.counts.unique_message_count,
        hist.counts.valid_message_count,
        hist.counts.analyzable_text_message_count,
    ) == (10, 10, 4, 6, 5, 4)
    by_imp = {x.import_id: x for x in hist.breakdown.contributions}
    assert (by_imp[imp_a].exclusive_count, by_imp[imp_a].effective_count) == (1, 1)
    assert (by_imp[imp_b].exclusive_count, by_imp[imp_b].effective_count) == (1, 5)
    assert math.isclose(sum(x.effective_share for x in by_imp.values()), 1.0)
    assert hist.breakdown.overlaps[0].shared_count == 4
    assert math.isclose(hist.breakdown.overlap_rate, 4 / 6)
    assert hist.conflict_message_count == 2

    pin = PinnedHighlight(
        pin_id="pin_b",
        group_id=ra.group.group_id,
        dataset_id=merged.dataset_id,
        source_type="memory",
        title="仅在乙的片段",
        summary="仅在乙",
        start_ts_ms=BASE,
        end_ts_ms=BASE + DAY,
        anchor_msg_id=MsgId("1006"),
        msg_ids=(MsgId("1006"),),
        created_at_ms=1,
    )
    c.pin_repo.add_pin(pin)
    c.pin_repo.add_pin(
        pin.model_copy(
            update={"pin_id": "pin_a", "anchor_msg_id": "1005", "msg_ids": (MsgId("1005"),)}
        )
    )

    impact = c.history_service.get_delete_impact(imp_b)
    assert impact.exclusive_message_count == 1
    assert impact.shared_message_count == 4
    assert impact.variant_rollback_count == 2
    assert impact.exclusive_member_count == 1
    assert {(d.name, d.remaining_import_count) for d in impact.datasets} == {
        ("合并", 1),
        (rb.dataset.name, 0),
    }

    # Deleting B restores A physically (all tables) and logically (every read surface).
    c.import_service.delete_import(imp_b)
    assert _snapshot(c, ra.dataset.dataset_id) == base_a
    assert _snapshot(c, merged.dataset_id) == base_a
    assert _dump_storage(c) == storage_a
    assert c.import_service.list_groups()[0].group_name == "旧群名"
    assert [p.pin_id for p in c.pin_repo.list_pins(merged.dataset_id)] == ["pin_a"]
    with c.db.read_connection() as conn:
        orphan = conn.execute(
            "SELECT COUNT(*) FROM message_variants v WHERE NOT EXISTS "
            "(SELECT 1 FROM imports i WHERE i.import_id = v.first_import_id)"
        ).fetchone()[0]
        fts = conn.execute(
            "SELECT COUNT(*) FROM messages_fts_trigram "
            "WHERE messages_fts_trigram MATCH '\"仅在乙\"'"
        ).fetchone()[0]
        cache = conn.execute("SELECT COUNT(*) FROM datasets WHERE name = ?", (rb.dataset.name,))
        assert (orphan, fts, cache.fetchone()[0]) == (0, 0, 0)


def test_m4_deleting_first_import_leaves_second_identical(tmp_path: Path) -> None:
    dir_a, dir_b = _write_pair(tmp_path)
    alone = build_container(AppConfig(data_dir=tmp_path / "alone"))
    r0 = alone.import_service.import_source(str(dir_b))
    c = build_container(AppConfig(data_dir=tmp_path / "joint"))
    ra = c.import_service.import_source(str(dir_a))
    rb = c.import_service.import_source(str(dir_b))
    c.import_service.delete_import(ra.import_record.import_id)
    assert _snapshot(c, rb.dataset.dataset_id) == _snapshot(alone, r0.dataset.dataset_id)


def test_m4_conflict_audit_separates_four_categories(tmp_path: Path) -> None:
    dir_a, dir_b = _write_pair(tmp_path)
    app = create_app(AppConfig(data_dir=tmp_path / "db"))
    with TestClient(app) as client:
        a = client.post("/api/imports", json={"source_path": str(dir_a)}).json()
        b = client.post("/api/imports", json={"source_path": str(dir_b)}).json()
        ids = [a["import_record"]["import_id"], b["import_record"]["import_id"]]
        gid = a["group"]["group_id"]
        ds = client.post(
            "/api/datasets", json={"group_id": gid, "name": "合并", "import_ids": ids}
        ).json()["dataset_id"]

        def audit(category: str) -> dict[str, Any]:
            res = client.get(f"/api/datasets/{ds}/history/conflicts", params={"category": category})
            assert res.status_code == 200, res.text
            assert CANARY not in res.text
            body: dict[str, Any] = res.json()
            assert body["totals"] == {
                "message_fact": 1,
                "field_completion": 1,
                "identity_observation": 3,
                "media_path": 1,
            }
            return body

        fact = audit("message_fact")["messages"][0]
        assert fact["msg_id"] == "1001"
        assert "is_recalled" in fact["contradicting_fields"]
        assert (fact["effective_import_id"], fact["decided_by"]) == (ids[1], "export_time")
        assert [v["is_recalled"] for v in fact["variants"]] == [True, False]
        assert fact["variants"][0]["is_effective"] and not fact["variants"][1]["is_effective"]

        completion = audit("field_completion")["messages"][0]
        assert completion["msg_id"] == "1003"
        assert completion["contradicting_fields"] == []
        assert set(completion["completing_fields"]) == {"elements", "reply_to_msg_id"}
        assert completion["variants"][0]["rendered_text"] == "[回复 新名片] 同意这个"

        identity = audit("identity_observation")
        assert {i["field_type"] for i in identity["identities"]} == {
            "group_card",
            "nickname",
            "title",
        }
        assert identity["identities"][0]["display_name"] == "新名片"

        media = audit("media_path")["media_paths"][0]
        assert media["md5"] == MD5_SHARED
        assert media["paths_by_import"] == {ids[0]: ["a/x.jpg"], ids[1]: ["b/y.jpg"]}
        assert media["available_by_import"] == {ids[0]: True, ids[1]: True}

        # A single import can never conflict with itself, regardless of import order.
        for r in (a, b):
            solo = client.get(f"/api/datasets/{r['dataset']['dataset_id']}/history/conflicts")
            assert set(solo.json()["totals"].values()) == {0}


def test_m4_media_backfill_and_rollback(tmp_path: Path) -> None:
    """The file exists only in B: A borrows it (marked), then falls back once B is deleted."""
    dir_a, dir_b = _write_pair(tmp_path)
    (dir_a / "resources" / "a" / "x.jpg").unlink()
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    ra = c.import_service.import_source(str(dir_a))
    gid, only_a = ra.group.group_id, (ra.import_record.import_id,)

    def state() -> tuple[bool, bool]:
        return c.asset_repo.resolve_batch_availability(
            gid, [MD5_SHARED], dataset_import_ids=only_a
        )[MD5_SHARED]

    assert state() == (False, False)
    rb = c.import_service.import_source(str(dir_b))
    assert state() == (True, True)
    c.import_service.delete_import(rb.import_record.import_id)
    assert state() == (False, False)
    assert c.asset_repo.resolve_local_path(gid, MD5_SHARED) is None


def test_m4_cross_group_merge_rejected_everywhere(tmp_path: Path) -> None:
    app = create_app(AppConfig(data_dir=tmp_path / "db"))
    with TestClient(app) as client:
        res = []
        for peer in ("111", "222"):
            d = write_chunked_export(
                tmp_path / peer, _export_a(), chat_info=make_chat_info(peer_uid=peer)
            )
            res.append(client.post("/api/imports", json={"source_path": str(d)}).json())
        gid = res[0]["group"]["group_id"]
        ids = [r["import_record"]["import_id"] for r in res]
        attempts = [
            client.post("/api/datasets", json={"group_id": gid, "name": "x", "import_ids": ids}),
            client.post(f"/api/groups/{gid}/merge-preview", json={"import_ids": ids}),
            client.patch(
                f"/api/datasets/{res[0]['dataset']['dataset_id']}", json={"import_ids": ids}
            ),
        ]
        for r in attempts:
            assert r.status_code == 409
            assert r.json()["error"]["code"] == "GROUP_MISMATCH"
        assert len(client.get(f"/api/groups/{gid}/datasets").json()) == 1


def test_m4_dataset_edit(tmp_path: Path) -> None:
    dir_a, dir_b = _write_pair(tmp_path)
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    ra = c.import_service.import_source(str(dir_a))
    rb = c.import_service.import_source(str(dir_b))
    both = [ra.import_record.import_id, rb.import_record.import_id]
    ds = c.import_service.create_dataset(ra.group.group_id, "合并", both)
    c.workbench_service.evaluate_metrics(ds.dataset_id)
    edited = c.history_service.update_dataset(
        ds.dataset_id, name=" 仅甲 ", import_ids=both[:1], start_ts_ms=BASE + 2000
    )
    assert (edited.name, edited.import_ids, edited.start_ts_ms) == (
        "仅甲",
        (both[0],),
        BASE + 2000,
    )
    assert c.import_service.get_dataset_summary(ds.dataset_id).counts.valid_message_count == 4
    ev, _ = c.workbench_service.evaluate_metrics(ds.dataset_id)
    assert ev["group.overview"].result.denominators["valid_message_count"] == 4
    cleared = c.history_service.update_dataset(ds.dataset_id, clear_window=True)
    assert cleared.start_ts_ms is None


# ---- 2. export-time trust and card/title observations ----------------------------------------


def test_m4_export_time_gate_confirmation_and_revert(tmp_path: Path) -> None:
    dir_a, dir_b = _write_pair(tmp_path, declared=False)
    app = create_app(AppConfig(data_dir=tmp_path / "db"))
    container: AppContainer = app.state.container
    with TestClient(app) as client:
        a = client.post("/api/imports", json={"source_path": str(dir_a)}).json()
        b = client.post("/api/imports", json={"source_path": str(dir_b)}).json()
        id_a, id_b = a["import_record"]["import_id"], b["import_record"]["import_id"]
        assert a["import_record"]["export_time_confidence"] != "high"
        gid = a["group"]["group_id"]
        ds = client.post(
            "/api/datasets", json={"group_id": gid, "name": "合并", "import_ids": [id_a, id_b]}
        ).json()["dataset_id"]

        def observations() -> dict[str, Any]:
            res = client.get(f"/api/datasets/{ds}/history/observations")
            assert res.status_code == 200 and CANARY not in res.text
            body: dict[str, Any] = res.json()
            return body

        def card_track(body: dict[str, Any]) -> dict[str, Any]:
            return next(
                t
                for t in body["tracks"]
                if t["member_key"] == "uid:u_3" and t["field_type"] == "group_card"
            )

        def is_recalled() -> bool:
            view = container.dataset_repo.open_view(DatasetId(ds))
            msg = view.get_message(MsgId("1001"))
            assert msg is not None
            return msg.is_recalled

        before = observations()
        assert before["mode"] == "unordered_snapshots" and before["downgrade_reason"]
        assert all(t["transitions"] == [] for t in before["tracks"])
        assert card_track(before)["has_difference"] is True
        assert is_recalled() is True  # untrusted times: the later import wins

        def patch(import_id: str, **body: Any) -> Any:
            return client.patch(f"/api/imports/{import_id}/export-time", json=body)

        too_early = patch(id_a, export_time_ms=BASE)
        assert too_early.status_code == 422
        assert too_early.json()["error"]["code"] == "INVALID_EXPORT_TIME"
        assert patch(id_a, export_time_ms=4_000_000_000_000).status_code == 422
        assert patch(id_a, revert=True).status_code == 422

        # Confirm A as the NEWER export: arbitration, profiles and observations all follow.
        t_new, t_old = BASE + 40 * DAY, BASE + 20 * DAY
        first = patch(id_a, export_time_ms=t_new).json()
        assert first["import_record"]["export_time_source"] == "user_confirmed"
        assert first["import_record"]["export_time_confidence"] == "high"
        assert first["changed_active_variant_count"] == 2
        assert is_recalled() is False
        assert observations()["mode"] == "unordered_snapshots"  # B is still untrusted

        assert patch(id_b, export_time_ms=t_new).status_code == 200
        assert observations()["mode"] == "unordered_snapshots"  # identical times are not an order

        patch(id_b, export_time_ms=t_old)
        ordered = observations()
        assert ordered["mode"] == "ordered" and ordered["downgrade_reason"] is None
        assert [i["import_id"] for i in ordered["imports"]] == [id_b, id_a]
        track = card_track(ordered)
        assert [p["observed_at_ms"] for p in track["points"]] == [t_old, t_new]
        assert [(t["from_values"], t["to_values"]) for t in track["transitions"]] == [
            (["新名片"], ["旧名片"])
        ]
        assert track["display_name"] == "旧名片"
        only_b = next(t for t in ordered["tracks"] if t["member_key"] == "uid:u_4")
        assert [p["status"] for p in only_b["points"]] == ["observed", "member_not_in_export"]
        assert only_b["transitions"] == [] and only_b["has_difference"] is False
        with container.db.read_connection() as conn:
            obs = {
                tuple(r)
                for r in conn.execute(
                    "SELECT observed_at_ms, observed_time_source, observed_time_confidence "
                    "FROM member_observations WHERE import_id = ?",
                    (id_a,),
                )
            }
            active = conn.execute(
                "SELECT is_recalled FROM messages WHERE msg_id = '1001'"
            ).fetchone()
        assert obs == {(t_new, "user_confirmed", "high")}
        assert int(active["is_recalled"]) == 0

        reverted = patch(id_a, revert=True).json()["import_record"]
        for key in ("export_time_ms", "export_time_source", "export_time_confidence"):
            assert reverted[key] == a["import_record"][key]
        assert observations()["mode"] == "unordered_snapshots"


def test_m4_declared_time_requires_explicit_override(tmp_path: Path) -> None:
    dir_a, _ = _write_pair(tmp_path)
    app = create_app(AppConfig(data_dir=tmp_path / "db"))
    with TestClient(app) as client:
        imp = client.post("/api/imports", json={"source_path": str(dir_a)}).json()["import_record"]
        assert imp["export_time_source"] == "declared_in_file"
        url = f"/api/imports/{imp['import_id']}/export-time"
        body: dict[str, Any] = {"export_time_ms": BASE + 30 * DAY}
        blocked = client.patch(url, json=body)
        assert (blocked.status_code, blocked.json()["error"]["code"]) == (
            409,
            "EXPORT_TIME_DECLARED",
        )
        ok = client.patch(url, json={**body, "override_declared": True}).json()["import_record"]
        assert ok["export_time_source"] == "user_confirmed"
        assert ok["original_export_time_source"] == "declared_in_file"
        assert ok["original_export_time_ms"] == imp["export_time_ms"]


# ---- 3. exact decomposition and period comparison --------------------------------------------


def test_m4_decomposition_is_exact_for_random_populations() -> None:
    rng = random.Random(20261222)
    for case in range(300):
        size = rng.randint(1, 60)
        a = {f"m{i}": rng.randint(1, 5000) for i in range(size) if rng.random() < 0.7} or {"m0": 3}
        b = {f"m{i}": rng.randint(1, 5000) for i in range(size) if rng.random() < 0.7} or {"m0": 7}
        if case % 10 == 0:
            b = {f"x{k}": v for k, v in b.items()}  # no continuing member at all
        total, per_capita = decompose_member_change(a, b)
        va, vb = sum(a.values()), sum(b.values())
        assert total.delta == vb - va
        assert total.residual == 0.0
        assert math.fsum(g.contribution for g in total.groups) == vb - va
        expected = vb / len(b) - va / len(a)
        assert abs(math.fsum(g.contribution for g in per_capita.groups) - expected) < 1e-9
        assert abs(per_capita.residual) < 1e-9
        assert per_capita.reference == ("continuing_mean" if a.keys() & b.keys() else "none")
        for dec in (total, per_capita):
            for g in dec.groups:
                members = math.fsum(
                    [*(m.contribution for m in g.top_members), g.others_contribution]
                )
                assert abs(members - g.contribution) < 1e-9
                assert g.member_count == len(g.top_members) + g.others_count


def test_m4_decomposition_matches_hand_calculation() -> None:
    total, per = decompose_member_change({"s": 10, "l": 2}, {"s": 6, "n": 3})
    assert [g.contribution for g in total.groups] == [-4, -2, 3]
    # mean 6 -> 4.5: continuing -4; lost -(2-10)/2 = +4; new (3-6)/2 = -1.5
    assert [g.contribution for g in per.groups] == [-4.0, 4.0, -1.5]
    assert (per.value_a, per.value_b, per.delta) == (6.0, 4.5, -1.5)


def _period_messages(*, bot: bool = True) -> list[dict[str, Any]]:
    """20 days: A = days 0-9, B = days 10-19. u_2 leaves, u_4 joins, bot answers u_1."""
    msgs: list[dict[str, Any]] = []
    u1, u2 = _sender("u_1", "甲"), _sender("u_2", "乙")
    u3, u4 = _sender("u_3", "丙"), _sender("u_4", "丁")
    robot = _sender("u_bot", "小助手")

    def add(
        day: int, hour: int, sender: dict[str, Any], elements: list[dict[str, Any]], **kw: Any
    ) -> None:
        idx = len(msgs) + 1
        ts = BASE + day * DAY + hour * 3_600_000 + idx * 1000
        msgs.append(
            make_message(str(idx), seq=str(idx), ts_ms=ts, sender=sender, elements=elements, **kw)
        )

    for day in range(10):
        add(day, 9, u1, [_text("今天继续讨论火锅安排")])
        add(day, 9, u2, [_at("u_1"), _text("火锅可以的")])
        add(day, 21, u3, [_text("晚上打游戏")])
    for day in range(10, 20):
        add(day, 21, u1, [_text("晚上一起露营")])
        add(day, 22, u4, [_at("u_1"), _text("露营带帐篷")])
        add(day, 22, u4, [_image(MD5_STICKER, "s.png", "sticker")])
        add(day, 23, u3, [_text("晚上打游戏")])
    add(19, 23, u3, [], recalled=True)
    if bot:
        for day in range(20):
            add(day, 12, u1, [_at("u_bot"), _text("查询天气")])
            add(day, 12, robot, [_at("u_1"), _text("天气晴朗")])
    msgs.sort(key=lambda m: m["timestamp"])
    return msgs


def _metric(body: dict[str, Any], key: str) -> dict[str, Any]:
    return next(m for m in body["metrics"] if m["key"] == key)


def _check_level(body: dict[str, Any], code: str) -> str | None:
    return next((c["level"] for c in body["checks"] if c["code"] == code), None)


def test_m4_period_comparison_explanation_and_evidence(tmp_path: Path) -> None:
    export = write_chunked_export(tmp_path / "exp", _period_messages())
    app = create_app(AppConfig(data_dir=tmp_path / "db"))
    with TestClient(app) as client:
        imp = client.post("/api/imports", json={"source_path": str(export)}).json()
        ds, gid = imp["dataset"]["dataset_id"], imp["group"]["group_id"]
        client.post(
            f"/api/groups/{gid}/bots/confirm",
            json={"confirmations": [{"member_key": "uid:u_bot", "is_bot_confirmed": True}]},
        )

        def compare(**kw: Any) -> dict[str, Any]:
            res = client.post("/api/compare/periods", json={"dataset_id": ds, **kw})
            assert res.status_code == 200, res.text
            assert CANARY not in res.text
            body: dict[str, Any] = res.json()
            return body

        options = client.get("/api/compare/periods/options", params={"dataset_id": ds}).json()
        assert options["coverage_days"] == 20
        assert "adjacent_months" not in options["available_presets"]

        body = compare()
        assert body["algorithm_version"] == "4.0.0"
        assert body["period_a"]["calendar_days"] == body["period_b"]["calendar_days"] == 10
        assert _check_level(body, "PERIOD_LENGTH") == "ok"
        assert (_metric(body, "valid_message_count")["value_a"]) == 50
        assert (_metric(body, "valid_message_count")["value_b"]) == 60
        assert _metric(body, "valid_message_count")["pct_change"] == pytest.approx(0.2)
        assert _metric(body, "recalled_count")["pct_change"] is None  # baseline is zero
        assert _metric(body, "recalled_count")["pct_reason"] == "BASE_ZERO"
        assert _metric(body, "recalled_count")["delta"] == 1
        assert _metric(body, "sticker_per_100")["value_b"] == pytest.approx(1000 / 60)

        exp = body["explanation"]
        assert exp["availability"] == "OK" and exp["evidence_tier"] == "recorded_fact"
        assert "不作因果断言" in exp["disclaimer"]
        groups = {g["group"]: g for g in exp["total"]["groups"]}
        assert groups["lost"]["contribution"] == -10 and groups["new"]["contribution"] == 20
        assert groups["continuing"]["contribution"] == 0
        assert groups["lost"]["top_members"][0]["display_name"] == "乙"
        assert groups["new"]["top_members"][0]["display_name"] == "丁"
        assert abs(exp["per_capita"]["residual"]) < 1e-9
        assert exp["per_capita"]["delta"] == pytest.approx(60 / 4 - 50 / 4)
        for axis in ("hours", "weekdays"):
            assert sum(b["delta"] for b in body[axis]["buckets"]) == 10
        assert body["hours"]["top_increase"][0] == 22
        assert body["hours"]["top_decrease"][0] == 9
        assert sum(c["count_b"] for c in body["composition"]) == 60

        topics = exp["topics"]
        assert topics["availability"] == "OK"
        entered = {t["term"]: t for t in topics["entered"]}
        assert "露营" in entered and entered["露营"]["pct_change"] is None
        assert entered["露营"]["rate_b"] == pytest.approx(20 * 1000 / 50)
        assert "火锅" in {t["term"] for t in topics["exited"]}

        def evidence(side: str, **sel: Any) -> dict[str, Any]:
            p = body[f"period_{side}"]
            res = client.post(
                "/api/compare/evidence",
                json={
                    "dataset_id": ds,
                    "start_ts_ms": p["start_ts_ms"],
                    "end_ts_ms": p["end_ts_ms"],
                    **sel,
                },
            )
            assert res.status_code == 200 and CANARY not in res.text
            out: dict[str, Any] = res.json()
            return out

        # Every drilldown returns exactly the count that was reported.
        for t in topics["entered"] + topics["exited"] + topics["rising"] + topics["cooling"]:
            assert evidence("a", term=t["term"])["total"] == t["count_a"]
            assert evidence("b", term=t["term"])["total"] == t["count_b"]
        for h in (9, 22):
            assert evidence("a", hour=h)["total"] == body["hours"]["buckets"][h]["count_a"]
        for wd in range(7):
            want = body["weekdays"]["buckets"][wd]["count_b"]
            assert evidence("b", weekday=wd)["total"] == want
        pairs = exp["network"]["increased_pairs"] + exp["network"]["decreased_pairs"]
        assert {p["status"] for p in pairs} == {"new", "vanished"}
        for p in pairs:
            pair = [p["member_a"], p["member_b"]]
            assert evidence("a", pair=pair)["total"] == p["count_a"]
            assert evidence("b", pair=pair)["total"] == p["count_b"]
        member = groups["new"]["top_members"][0]
        page = evidence("b", member_key=member["member_key"], limit=3)
        assert page["total"] == member["value_b"] and len(page["items"]) == 3

        # Three scopes change volume and interactions together and keep the partition exact.
        human = compare(interaction_scope="human_only")
        cross = compare(interaction_scope="bot_human")
        assert _metric(human, "valid_message_count")["value_a"] == 40
        assert _metric(cross, "valid_message_count")["value_a"] == 50
        for side in ("value_a", "value_b"):
            total = _metric(body, "interaction_total")[side]
            assert total == (
                _metric(human, "interaction_total")[side]
                + _metric(cross, "interaction_total")[side]
            )
        assert "uid:u_bot" not in human["members"]
        assert human["period_a"]["start_date"] == body["period_a"]["start_date"]

        # Custom unequal, empty, and low-sample periods degrade explicitly.
        def custom(a0: str, a1: str, b0: str, b1: str) -> dict[str, Any]:
            return compare(
                preset="custom",
                period_a={"start_date": a0, "end_date": a1},
                period_b={"start_date": b0, "end_date": b1},
            )

        unequal = custom("2025-10-10", "2025-10-13", "2025-10-20", "2025-10-29")
        assert _check_level(unequal, "PERIOD_LENGTH") == "warn"
        assert unequal["hours"]["rank_basis"] == "delta_per_day"
        assert _metric(unequal, "calendar_daily_avg")["delta"] == pytest.approx(60 / 10 - 20 / 4)
        empty = custom("2025-09-01", "2025-09-10", "2025-10-10", "2025-10-19")
        assert empty["explanation"]["availability"] == "NOT_APPLICABLE"
        assert empty["explanation"]["total"] is None
        assert _metric(empty, "valid_message_count")["pct_change"] is None
        assert _metric(empty, "valid_message_count")["delta"] == 50
        assert _metric(empty, "per_capita")["availability"] == "NOT_APPLICABLE"
        assert _check_level(empty, "SAMPLE_SIZE") == "block"
        assert _check_level(empty, "PERIOD_COVERAGE") == "warn"
        few = custom("2025-10-10", "2025-10-11", "2025-10-20", "2025-10-29")
        assert few["explanation"]["availability"] == "INSUFFICIENT_SAMPLE"
        overlap = custom("2025-10-10", "2025-10-20", "2025-10-15", "2025-10-25")
        assert _check_level(overlap, "PERIOD_OVERLAP") == "warn"
        for bad in (
            {"preset": "custom"},
            {"preset": "adjacent_months"},
            {
                "preset": "custom",
                "period_a": {"start_date": "2025-10-12", "end_date": "2025-10-11"},
                "period_b": {"start_date": "2025-10-12", "end_date": "2025-10-13"},
            },
        ):
            res = client.post("/api/compare/periods", json={"dataset_id": ds, **bad})
            assert (res.status_code, res.json()["error"]["code"]) == (422, "INVALID_PERIOD")


# ---- 4. cross-group isolation ----------------------------------------------------------------

_FORBIDDEN_KEYS = {"member_key", "display_name", "members", "md5", "term", "msg_id", "clean_text"}


def _all_keys(node: Any) -> set[str]:
    if isinstance(node, dict):
        return set(node) | {k for v in node.values() for k in _all_keys(v)}
    if isinstance(node, list):
        return {k for v in node for k in _all_keys(v)}
    return set()


def test_m4_cross_group_comparison_never_links_members(tmp_path: Path) -> None:
    """Both groups share member names, uids, and one sticker MD5; nothing may be matched."""
    app = create_app(AppConfig(data_dir=tmp_path / "db"))
    with TestClient(app) as client:
        sides = []
        for peer, msgs in (("111", _period_messages()), ("222", _period_messages(bot=False))):
            d = write_chunked_export(
                tmp_path / peer,
                msgs,
                chat_info=make_chat_info(peer_uid=peer, name=f"群{peer}"),
            )
            sides.append(client.post("/api/imports", json={"source_path": str(d)}).json())
        ds_a, ds_b = (s["dataset"]["dataset_id"] for s in sides)
        res = client.post("/api/compare/datasets", json={"dataset_a": ds_a, "dataset_b": ds_b})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["same_group"] is False
        assert body["identity_isolation"] == "strict" and body["member_level_available"] is False
        assert body["shared_message_count"] is None and body["shared_import_count"] is None
        assert not _all_keys(body) & _FORBIDDEN_KEYS
        for secret in (CANARY, MD5_STICKER, "uid:", "u_1", "甲", "乙", "丙", "丁", "露营"):
            assert secret not in res.text
        assert _metric(body, "valid_message_count")["value_a"] == 110
        assert _metric(body, "valid_message_count")["value_b"] == 70
        assert body["side_a"]["concentration"]["speaker_count"] == 5
        assert body["side_b"]["concentration"]["speaker_count"] == 4
        assert _check_level(body, "GROUP_RELATION") == "info"

        # Each side equals the group's own numbers: the other group contributes nothing.
        members_a = client.get(f"/api/groups/{sides[0]['group']['group_id']}/members").json()
        assert len(members_a) == 5

        same = client.post("/api/compare/datasets", json={"dataset_a": ds_a, "dataset_b": ds_a})
        assert same.status_code == 422


def test_m4_same_group_datasets_report_relation_and_overlap(tmp_path: Path) -> None:
    dir_a, dir_b = _write_pair(tmp_path)
    app = create_app(AppConfig(data_dir=tmp_path / "db"))
    with TestClient(app) as client:
        a = client.post("/api/imports", json={"source_path": str(dir_a)}).json()
        b = client.post("/api/imports", json={"source_path": str(dir_b)}).json()
        res = client.post(
            "/api/compare/datasets",
            json={
                "dataset_a": a["dataset"]["dataset_id"],
                "dataset_b": b["dataset"]["dataset_id"],
            },
        )
        body = res.json()
        assert body["same_group"] is True
        assert (body["shared_message_count"], body["shared_import_count"]) == (4, 0)
        assert body["overlap_days"] == 1
        assert _check_level(body, "SHARED_MESSAGES") == "warn"
        assert not _all_keys(body) & _FORBIDDEN_KEYS


# ---- 5. small pure pieces --------------------------------------------------------------------


def test_m4_variant_diff_ignores_expiring_media_urls(tmp_path: Path) -> None:
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    variants = []
    for n, url in enumerate(("https://x.invalid/1?rkey=a", "https://x.invalid/1?rkey=b")):
        elem = {"type": "image", "data": {"md5": MD5_SHARED, "subType": "photo", "url": url}}
        d = write_chunked_export(
            tmp_path / f"e{n}",
            [make_message("1", seq="1", ts_ms=BASE, sender=_sender("u_1", "甲"), elements=[elem])],
        )
        r = c.import_service.import_source(str(d))
        variants.append(next(iter(c.dataset_repo.open_view(r.dataset.dataset_id).iter_messages())))
    diff = diff_variants(*variants)
    assert categorize(diff.contradicting_fields, diff.completing_fields).value == "media_path"


def test_m4_local_clock_matches_calendar() -> None:
    clock = LocalClock(resolve_timezone("Asia/Shanghai"))
    day, weekday, hour = clock.parts(BASE)
    assert (day.isoformat(), weekday, hour) == ("2025-10-10", 4, 0)
    assert clock.parts(BASE - 1)[2] == 23
