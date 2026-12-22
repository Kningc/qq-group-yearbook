"""Regressions from the first M4 acceptance: provenance, isolation, scope, and thread safety."""

from __future__ import annotations

import io
import time
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from app.config import AppConfig
from app.container import AppContainer
from app.domain.ids import DatasetId, PlanId
from app.main import create_app
from app.recap.planner import apply_plan_updates
from app.services.studio_snapshot_builder import refresh_snapshot_pins
from app.storage import codec
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import (
    make_message,
    make_metadata,
    make_sender,
    write_chunked_export,
)

DAY = 86_400_000
BASE = 1_760_025_600_000  # 2025-10-10 00:00 Asia/Shanghai
TOKEN = "仅乙导出含有的片段"


def _msg(mid: int, *, uid: int = 1, day: int = 0, text: str = "普通记录") -> dict[str, Any]:
    return make_message(
        str(mid),
        seq=str(mid),
        ts_ms=BASE + day * DAY + mid * 1000,
        sender=make_sender(f"u_{uid}", group_card=f"成员{uid}"),
        elements=[{"type": "text", "data": {"text": text}}],
    )


class Api:
    """Thin JSON helper around the real app; every call asserts success unless told otherwise."""

    def __init__(self, client: TestClient, root: Path) -> None:
        self.client = client
        self.root = root
        self.group_id = ""
        self._n = 0

    @property
    def container(self) -> AppContainer:
        container: AppContainer = self.client.app.state.container  # type: ignore[attr-defined]
        return container

    def call(self, method: str, url: str, body: Any = None, status: int = 200) -> Any:
        res = self.client.request(method, f"/api{url}", json=body)
        assert res.status_code == status, res.text[:300]
        return res.json()

    def write(self, rows: list[dict[str, Any]], *, declared: bool = True) -> str:
        self._n += 1
        when = f"2025-11-{self._n:02d}T12:00:00+08:00"
        meta = make_metadata({"exportedAt": when}) if declared else None
        return str(write_chunked_export(self.root / f"src{self._n}", rows, metadata=meta))

    def add(self, *rows: dict[str, Any]) -> tuple[str, str]:
        res = self.call("POST", "/imports", {"source_path": self.write(list(rows))})
        self.group_id = res["group"]["group_id"]
        return res["import_record"]["import_id"], res["dataset"]["dataset_id"]

    def dataset(self, imports: list[str], **window: int) -> str:
        body = {"group_id": self.group_id, "name": "合成", "import_ids": imports, **window}
        dataset_id: str = self.call("POST", "/datasets", body)["dataset_id"]
        return dataset_id

    def pin(self, ds: str, *mids: int, start: int = BASE, end: int = BASE + DAY) -> str:
        body = {
            "title": "钉选",
            "summary": "摘要",
            "msg_ids": [str(m) for m in mids],
            "start_ts_ms": start,
            "end_ts_ms": end,
        }
        pin_id: str = self.call("POST", f"/datasets/{ds}/pins", body)["pin_id"]
        return pin_id

    def pins(self, ds: str) -> set[str]:
        return {p["pin_id"] for p in self.call("GET", f"/datasets/{ds}/pins")}

    def texts(self, ds: str) -> dict[str, str]:
        items = self.call("GET", f"/datasets/{ds}/messages")["items"]
        return {m["msg_id"]: m["rendered_text"] for m in items}


@pytest.fixture
def api(tmp_path: Path) -> Iterator[Api]:
    with TestClient(create_app(AppConfig(data_dir=tmp_path / "db"))) as client:
        yield Api(client, tmp_path)


# ---- reports always know every import they quote ---------------------------------------------


def test_new_pin_from_edited_dataset_rebuilds_the_draft(api: Api) -> None:
    a, _ = api.add(_msg(1))
    b, _ = api.add(_msg(2, text=TOKEN))
    ds = api.dataset([a])
    plan = api.call("POST", f"/datasets/{ds}/plans", {"title": "草稿"})
    edit = f"/datasets/{ds}/plans/{plan['plan_id']}"

    # Same scope: only the excerpts are refreshed.
    same = api.call("PUT", edit, {"pinned_ids": [api.pin(ds, 1)]})
    assert same["version_pins"]["dataset_scope_hash"] == plan["version_pins"]["dataset_scope_hash"]
    assert same["plan_version"] == plan["plan_version"] + 1
    assert same["version_pins"]["import_ids"] == [a]

    before_snap = api.container.recap_repo.get_snapshot(same["snapshot_id"])
    assert before_snap is not None
    before = before_snap.payload["metrics"]

    # Changed scope: statistics, excerpts, and the source list move together.
    api.call("PATCH", f"/datasets/{ds}", {"import_ids": [a, b]})
    moved = api.call("PUT", edit, {"title": "改名", "pinned_ids": [api.pin(ds, 2)]})
    assert moved["title"] == "改名"
    assert set(moved["version_pins"]["import_ids"]) == {a, b}
    snap = api.container.recap_repo.get_snapshot(moved["snapshot_id"])
    assert snap is not None
    assert snap.version_pins.import_ids == tuple(moved["version_pins"]["import_ids"])
    assert snap.payload["metrics"] != before
    assert [q["text"] for p in snap.payload["pinned_items"] for q in p["quotes"]].count(TOKEN) == 1


def _legacy_plan(api: Api, ds: str, before: list[str], after: list[str], mid: int) -> str:
    """Recreate a report saved by the old code: new excerpts, but the old source list."""
    api.call("PATCH", f"/datasets/{ds}", {"import_ids": before})
    plan_id = api.call("POST", f"/datasets/{ds}/plans", {"title": "旧报告"})["plan_id"]
    api.call("PATCH", f"/datasets/{ds}", {"import_ids": after})
    pin = api.pin(ds, mid)
    c = api.container
    plan = c.recap_repo.get_plan(PlanId(plan_id))
    dataset = c.dataset_repo.get_dataset(DatasetId(ds))
    assert plan is not None and dataset is not None
    now = int(time.time() * 1000)
    plan = c.recap_repo.save_plan(apply_plan_updates(plan, now_ms=now, pinned_ids=[pin]))
    refresh_snapshot_pins(
        plan=plan,
        ds=dataset,
        now_ms=now,
        dataset_repo=c.dataset_repo,
        pin_repo=c.pin_repo,
        recap_repo=c.recap_repo,
    )
    _strip_sources(api, plan_id)
    return str(plan_id)


def _strip_sources(api: Api, plan_id: str) -> None:
    """Older versions stored excerpts without any internal origin."""
    repo = api.container.recap_repo
    plan = repo.get_plan(PlanId(plan_id))
    assert plan is not None and plan.snapshot_id is not None
    snap = repo.get_snapshot(plan.snapshot_id)
    assert snap is not None
    for item in snap.payload["pinned_items"]:
        for quote in item["quotes"]:
            quote.pop("source", None)
            quote.pop("listed_sources", None)
    repo.save_snapshot(snap)


@pytest.mark.parametrize("frozen", [False, True])
@pytest.mark.parametrize("purge", [False, True])
def test_reports_with_incomplete_sources_are_found_on_delete(
    api: Api, frozen: bool, purge: bool
) -> None:
    a, _ = api.add(_msg(1))
    b, _ = api.add(_msg(2, text=TOKEN))
    ds = api.dataset([a])
    plan = _legacy_plan(api, ds, [a], [a, b], 2)
    if frozen:
        api.call("POST", f"/datasets/{ds}/plans/{plan}/freeze")
    preview = f"/api/plans/{plan}/preview"
    assert TOKEN in api.client.get(preview).text

    impact = api.call("GET", f"/imports/{b}/delete-impact")
    assert [p["plan_id"] for p in impact["plans"]] == [plan]
    api.call("DELETE", f"/imports/{b}?delete_frozen_plans={str(purge).lower()}")

    exports = [
        api.client.get(preview),
        api.client.post(f"/api/plans/{plan}/export/html"),
        api.client.post(f"/api/plans/{plan}/export/zip"),
    ]
    if frozen and not purge:
        assert [r.status_code for r in exports] == [200] * 3
        assert api.call("GET", f"/groups/{api.group_id}/plans")[0]["source_imports_removed"]
        with zipfile.ZipFile(io.BytesIO(exports[2].content)) as z:
            assert any(TOKEN.encode() in z.read(n) for n in z.namelist())
    else:
        assert [r.status_code for r in exports] == [404] * 3
        with api.container.db.read_connection() as conn:
            left = conn.execute("SELECT COUNT(*) FROM analysis_snapshots").fetchone()[0]
        assert left == 0


def test_shared_text_does_not_tie_a_report_to_an_unrelated_import(api: Api) -> None:
    """Only excerpts that exist nowhere in the listed sources may pull in another import."""
    a, _ = api.add(_msg(1, text="两份都有"), _msg(2, text="甲的版本"))
    b, _ = api.add(_msg(1, text="两份都有"), _msg(2, text="乙的版本"))
    ds = api.dataset([a])
    shared = _legacy_plan(api, ds, [a], [a, b], 1)
    own = _legacy_plan(api, ds, [a], [a], 2)
    other = _legacy_plan(api, ds, [a], [a, b], 2)
    impact = api.call("GET", f"/imports/{b}/delete-impact")
    assert {p["plan_id"] for p in impact["plans"]} == {other}
    api.call("DELETE", f"/imports/{b}?delete_frozen_plans=true")
    left = {p["plan_id"] for p in api.call("GET", f"/groups/{api.group_id}/plans")}
    assert left == {shared, own}


def _frozen(api: Api, ds: str, title: str, mid: int, *, legacy: bool, day: int = 0) -> str:
    pin = api.pin(ds, mid, start=BASE + day * DAY, end=BASE + (day + 1) * DAY - 1)
    body = {"title": title, "pinned_ids": [pin]}
    plan_id: str = api.call("POST", f"/datasets/{ds}/plans", body)["plan_id"]
    if legacy:
        _strip_sources(api, plan_id)
    api.call("POST", f"/datasets/{ds}/plans/{plan_id}/freeze")
    return plan_id


def _impact(api: Api, import_id: str) -> tuple[set[str], set[str]]:
    res = api.call("GET", f"/imports/{import_id}/delete-impact")
    return {p["title"] for p in res["plans"]}, {p["title"] for p in res["uncertain_plans"]}


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize(
    ("mid", "uid", "day", "text"),
    [
        (2, 1, 0, "乙的话"),
        (2, 1, -365, "乙的话"),
        (2, 1, 0, "甲的话"),  # same sender, minute, and text, but another message
        (1, 1, 0, "甲的话"),  # the very same message exported twice
        (62, 1, 0, "乙的话"),
        (2, 2, 0, "乙的话"),
    ],
)
def test_kept_report_never_becomes_the_property_of_another_import(
    api: Api, legacy: bool, mid: int, uid: int, day: int, text: str
) -> None:
    a, da = api.add(_msg(1, text="甲的话"))
    b, db = api.add(_msg(mid, uid=uid, day=day, text=text))
    pa = _frozen(api, da, "仅甲", 1, legacy=legacy)
    pb = _frozen(api, db, "仅乙", mid, legacy=legacy, day=day)
    before = _impact(api, b)
    assert before == ({"仅乙"}, set())
    api.call("DELETE", f"/imports/{a}")
    assert _impact(api, b) == before
    api.call("DELETE", f"/imports/{b}?delete_frozen_plans=true")
    assert "甲的话" in api.client.get(f"/api/plans/{pa}/preview").text
    assert api.client.get(f"/api/plans/{pb}/preview").status_code == 404


def _drop_pins_and_import(api: Api, import_id: str) -> None:
    """State left by an older version: the source is gone and nothing recorded what it held."""
    api.container.group_repo.delete_import(import_id)  # type: ignore[arg-type]
    with api.container.db.transaction() as conn:
        conn.execute("DELETE FROM pinned_highlights")


@pytest.mark.parametrize("text", ["甲的话", "乙的话"])
def test_unprovable_origin_is_listed_but_never_deleted(api: Api, text: str) -> None:
    a, da = api.add(_msg(1, text="甲的话"))
    b, _ = api.add(_msg(2, text=text))
    pa = _frozen(api, da, "旧报告", 1, legacy=True)
    _drop_pins_and_import(api, a)
    assert _impact(api, b) == (set(), {"旧报告"})
    api.call("DELETE", f"/imports/{b}?delete_frozen_plans=true")
    assert "甲的话" in api.client.get(f"/api/plans/{pa}/preview").text


def test_repeated_text_across_years_needs_evidence(api: Api) -> None:
    """Only the pin proves which message was quoted; look-alikes are at most uncertain."""
    a, _ = api.add(_msg(1, day=-365, text="下周见"))
    b, _ = api.add(_msg(2, text="下周见"))
    ds = api.dataset([a])
    plan = _legacy_plan(api, ds, [a], [a, b], 2)
    assert _impact(api, b) == ({"旧报告"}, set())

    repo = api.container.recap_repo
    stored = repo.get_plan(PlanId(plan))
    assert stored is not None and stored.snapshot_id is not None
    snap = repo.get_snapshot(stored.snapshot_id)
    assert snap is not None
    with api.container.db.transaction() as conn:
        conn.execute("DELETE FROM pinned_highlights")
    # The span still fixes the year, so A's message is ruled out, but B is no longer proven.
    assert _impact(api, b) == (set(), {"旧报告"})
    for item in snap.payload["pinned_items"]:
        item["start_ts_ms"] = BASE - 400 * DAY
    repo.save_snapshot(snap)
    assert _impact(api, b) == (set(), {"旧报告"})
    api.call("DELETE", f"/imports/{b}?delete_frozen_plans=true")
    assert "下周见" in api.client.get(f"/api/plans/{plan}/preview").text


def _quotes(api: Api, plan_id: str) -> list[dict[str, Any]]:
    repo = api.container.recap_repo
    plan = repo.get_plan(PlanId(plan_id))
    assert plan is not None and plan.snapshot_id is not None
    snap = repo.get_snapshot(plan.snapshot_id)
    assert snap is not None
    return [q for item in snap.payload["pinned_items"] for q in item["quotes"]]


@pytest.mark.parametrize("settled", [False, True])
@pytest.mark.parametrize("keep_pin", [False, True])
@pytest.mark.parametrize(("mid", "day"), [(2, 0), (3, 0), (3, -365)])
def test_an_import_added_after_the_report_is_never_its_proven_source(
    api: Api, settled: bool, keep_pin: bool, mid: int, day: int
) -> None:
    """The report quotes B without listing it, B was deleted by an old version, then C arrives."""
    a, _ = api.add(_msg(1, uid=9, text="甲文"))
    b, _ = api.add(_msg(2, text="下周见"))
    ds = api.dataset([a])
    plan = _legacy_plan(api, ds, [a], [a, b], 2)
    api.call("POST", f"/datasets/{ds}/plans/{plan}/freeze")
    pins = api.container.pin_repo.list_pins(DatasetId(ds))
    api.container.group_repo.delete_import(b)  # type: ignore[arg-type]
    if keep_pin:  # versions before M4 left such pins behind
        api.container.pin_repo.add_pin(pins[0])
    c, dc = api.add(_msg(mid, day=day, text="下周见"))
    sure = _frozen(api, dc, "确实引用丙", mid, legacy=False, day=day)
    if settled:
        extra, _ = api.add(_msg(4, uid=7))
        api.call("DELETE", f"/imports/{extra}")
    assert _impact(api, c)[0] == {"确实引用丙"}
    assert all(c not in (q.get("source") or {}).get("import_ids", []) for q in _quotes(api, plan))
    api.call("DELETE", f"/imports/{c}?delete_frozen_plans=true")
    assert "下周见" in api.client.get(f"/api/plans/{plan}/preview").text
    assert api.client.get(f"/api/plans/{sure}/preview").status_code == 404


@pytest.mark.parametrize("change", ["swap", "expand", "swap-back", "before-freeze", "old-pin"])
@pytest.mark.parametrize("remove_b", ["no", "old-version", "keep-reports"])
def test_a_changed_selection_is_no_proof_for_an_overlapping_import(
    api: Api, change: str, remove_b: str
) -> None:
    """B and C hold the identical message; the report quotes B, the dataset later selects C."""
    a, _ = api.add(_msg(1, uid=9), _msg(90))
    b, _ = api.add(_msg(2, text="同一条"), _msg(8))
    c, dc = api.add(_msg(2, text="同一条"), _msg(9))
    ds = api.dataset([a])
    plan = _legacy_plan(api, ds, [a], [a, b], 2)
    freeze = f"/datasets/{ds}/plans/{plan}/freeze"
    if change != "before-freeze":
        api.call("POST", freeze)
    if change == "old-pin":  # made before selections were recorded
        with api.container.db.transaction() as conn:
            conn.execute("UPDATE pinned_highlights SET scope_import_ids_json = NULL")
    api.call(
        "PATCH", f"/datasets/{ds}", {"import_ids": [a, b, c] if change == "expand" else [a, c]}
    )
    if change == "swap-back":
        api.call("PATCH", f"/datasets/{ds}", {"import_ids": [a, b]})
        api.call("PATCH", f"/datasets/{ds}", {"import_ids": [a, c]})
    if change == "before-freeze":
        api.call("POST", freeze)
    assert len(api.pins(ds)) == 1
    sure = _frozen(api, dc, "确实引用丙", 2, legacy=False)
    if remove_b == "old-version":
        api.container.group_repo.delete_import(b)  # type: ignore[arg-type]
    elif remove_b == "keep-reports":
        api.call("DELETE", f"/imports/{b}")

    assert _impact(api, c) == ({"确实引用丙"}, {"旧报告"})
    assert "source" not in _quotes(api, plan)[0]
    api.call("DELETE", f"/imports/{c}?delete_frozen_plans=true")
    assert "同一条" in api.client.get(f"/api/plans/{plan}/preview").text
    assert api.client.get(f"/api/plans/{sure}/preview").status_code == 404
    api.call("DELETE", f"/plans/{plan}")
    assert api.client.get(f"/api/plans/{plan}/preview").status_code == 404


def test_pin_scope_is_kept_exactly_while_the_selection_is_unchanged(api: Api) -> None:
    a, _ = api.add(_msg(1))
    b, _ = api.add(_msg(1), _msg(2))
    ds = api.dataset([a, b])
    api.pin(ds, 1)

    def scope() -> tuple[str, ...] | None:
        return api.container.pin_repo.list_pins(DatasetId(ds))[0].scope_import_ids

    assert scope() == (a, b)
    api.call("PATCH", f"/datasets/{ds}", {"name": "改名", "end_ts_ms": BASE + DAY})
    assert scope() == (a, b)
    api.call("DELETE", f"/imports/{b}")
    assert scope() is None


@pytest.mark.parametrize("picked", [(2,), (1,), (2, 1), (1, 2)])
def test_backfilled_origin_names_the_exact_message(api: Api, picked: tuple[int, ...]) -> None:
    """Two identical messages in one minute: the pin's order says which excerpt is which."""
    a, da = api.add(_msg(1, text="下周见"), _msg(2, text="下周见"))
    body = {"title": "报告", "pinned_ids": [api.pin(da, *picked)]}
    plan = api.call("POST", f"/datasets/{da}/plans", body)["plan_id"]
    expected = [q["source"] for q in _quotes(api, plan)]
    assert [s["msg_id"] for s in expected] == [str(m) for m in picked]
    _strip_sources(api, plan)
    other, _ = api.add(_msg(3, uid=9))
    api.call("DELETE", f"/imports/{other}")
    assert [q["source"] for q in _quotes(api, plan)] == expected
    assert expected[0]["import_ids"] == [a]


def test_unidentified_excerpt_gets_no_guessed_origin(api: Api) -> None:
    a, da = api.add(_msg(1, text="下周见"), _msg(2, text="下周见"))
    plan = _frozen(api, da, "报告", 2, legacy=True)
    with api.container.db.transaction() as conn:
        conn.execute("DELETE FROM pinned_highlights")
    other, _ = api.add(_msg(3, text="下周见"))
    another, _ = api.add(_msg(4, uid=9))
    api.call("DELETE", f"/imports/{another}")
    quote = _quotes(api, plan)[0]
    assert "source" not in quote and quote["listed_sources"] == [a]
    # Knowing that A covers the excerpt is enough to keep the report tied to A only.
    api.call("DELETE", f"/imports/{a}")
    assert _impact(api, other) == (set(), set())


@pytest.mark.parametrize("rule", [{}, {"v": 2}])
def test_origin_written_by_an_older_rule_is_not_trusted(api: Api, rule: dict[str, int]) -> None:
    a, _ = api.add(_msg(1, uid=9))
    b, _ = api.add(_msg(2, text="下周见"))
    ds = api.dataset([a])
    plan = _legacy_plan(api, ds, [a], [a, b], 2)
    c, _ = api.add(_msg(3, text="下周见"))
    repo = api.container.recap_repo
    stored = repo.get_plan(PlanId(plan))
    assert stored is not None and stored.snapshot_id is not None
    snap = repo.get_snapshot(stored.snapshot_id)
    assert snap is not None
    snap.payload["pinned_items"][0]["quotes"][0]["source"] = {
        **rule,
        "msg_id": "3",
        "variant_hash": "x",
        "ts_ms": BASE + 3000,
        "import_ids": [c],
    }
    repo.save_snapshot(snap)
    assert _impact(api, c)[0] == set()
    assert _impact(api, b)[0] == {"旧报告"}
    other, _ = api.add(_msg(4, uid=7))
    api.call("DELETE", f"/imports/{other}")
    source = _quotes(api, plan)[0]["source"]
    assert (source["msg_id"], source["import_ids"]) == ("2", [b])


def test_excerpt_origin_stays_internal(api: Api) -> None:
    a, da = api.add(_msg(1, text="甲的话"))
    plan = _frozen(api, da, "报告", 1, legacy=False)
    repo = api.container.recap_repo
    stored = repo.get_plan(PlanId(plan))
    assert stored is not None and stored.snapshot_id is not None
    snap = repo.get_snapshot(stored.snapshot_id)
    assert snap is not None
    source = snap.payload["pinned_items"][0]["quotes"][0]["source"]
    assert (source["msg_id"], source["ts_ms"], source["import_ids"]) == ("1", BASE + 1000, [a])

    bundle = str(api.call("GET", f"/plans/{plan}/preview")["bundle"])
    html = api.client.post(f"/api/plans/{plan}/export/html").text
    archive = api.client.post(f"/api/plans/{plan}/export/zip").content
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        files = [z.read(n).decode("utf-8", "ignore") for n in z.namelist()]
    for text in (bundle, html, *files):
        assert source["variant_hash"] not in text and "variant_hash" not in text


# ---- isolation: members survive while any import still carries them ----------------------------


def test_member_with_only_losing_variants_survives_deletions(api: Api) -> None:
    _, da = api.add(_msg(1, uid=1))
    b, _ = api.add(_msg(1, uid=2))
    c, _ = api.add(_msg(9, uid=3))

    def view() -> tuple[Any, ...]:
        summary = api.call("GET", f"/datasets/{da}/summary")
        members = [
            (m["display_name"], m["hide_in_share"], m["is_bot_confirmed"])
            for m in summary["members"]
        ]
        item = api.call("GET", f"/datasets/{da}/messages")["items"][0]
        return members, item["sender_display_name"]

    key = api.call("GET", f"/datasets/{da}/summary")["members"][0]["member_key"]
    api.call(
        "PATCH",
        f"/groups/{api.group_id}/members/{key}",
        {"custom_display_name": "自定义名", "hide_in_share": True, "is_bot_confirmed": True},
    )
    before = view()
    assert before == ([("自定义名", True, True)], "自定义名")
    api.call("DELETE", f"/imports/{c}")
    assert view() == before
    api.call("DELETE", f"/imports/{b}")
    assert view() == before
    # Members no import carries any more are still removed.
    keys = {str(m.member_key) for m in api.container.member_repo.list_members(api.group_id)}  # type: ignore[arg-type]
    assert keys == {key}


# ---- pins follow the effective variant and the window -----------------------------------------


def test_pins_are_dropped_when_arbitration_or_window_changes(api: Api) -> None:
    a, _ = api.add(_msg(1, text="甲文"), _msg(2, day=1))
    b, _ = api.add(_msg(1, text="乙文"))
    ds = api.dataset([a, b])
    api.pin(ds, 1)
    kept = api.pin(ds, 2)
    late = {"start": BASE + DAY, "end": BASE + 2 * DAY}
    span_in, span_out = api.pin(ds, **late), api.pin(ds, end=BASE + DAY - 1)

    res = api.call(
        "PATCH",
        f"/imports/{a}/export-time",
        {"override_declared": True, "export_time_ms": BASE + 60 * DAY},
    )
    assert (res["changed_active_variant_count"], res["removed_pin_count"]) == (1, 1)
    assert api.texts(ds)["1"] == "甲文"
    assert api.pins(ds) == {kept, span_in, span_out}

    requoted = api.pin(ds, 1)
    api.call("PATCH", f"/datasets/{ds}", {"start_ts_ms": BASE + DAY})
    assert api.pins(ds) == {kept, span_in}
    api.call("PATCH", f"/datasets/{ds}", {"clear_window": True})
    assert requoted not in api.pins(ds)


# ---- one rule for user-supplied export times ---------------------------------------------------


def test_export_time_rules_apply_on_first_import(api: Api) -> None:
    path = api.write([_msg(1)])
    declared_ms = 1_761_969_600_000  # 2025-11-01T12:00:00+08:00
    good = BASE + 90 * DAY

    def post(ms: int, status: int, **extra: Any) -> Any:
        body = {"source_path": path, "user_confirmed_export_time_ms": ms, **extra}
        return api.call("POST", "/imports", body, status)

    assert post(good, 409)["error"]["code"] == "EXPORT_TIME_DECLARED"
    for bad in (BASE - 1, 4_102_444_800_000):
        res = post(bad, 422, override_declared=True)
        assert res["error"]["code"] == "INVALID_EXPORT_TIME"
    with api.container.db.read_connection() as conn:
        for table in ("imports", "messages", "members", "datasets"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0

    # Repeating the declared value is not an override.
    same = post(declared_ms, 200)["import_record"]
    assert same["export_time_source"] == "declared_in_file"
    assert same["original_export_time_source"] is None

    rec = post(good, 200, override_declared=True, allow_duplicate=True)["import_record"]
    assert (rec["export_time_ms"], rec["export_time_source"]) == (good, "user_confirmed")
    url = f"/imports/{rec['import_id']}/export-time"
    back = api.call("PATCH", url, {"revert": True})["import_record"]
    assert (back["export_time_ms"], back["export_time_source"], back["export_time_confidence"]) == (
        declared_ms,
        "declared_in_file",
        "high",
    )


def test_undeclared_time_can_be_confirmed_on_import_and_reverted(api: Api) -> None:
    path = api.write([_msg(1)], declared=False)
    body = {"source_path": path, "user_confirmed_export_time_ms": BASE + 5 * DAY}
    rec = api.call("POST", "/imports", body)["import_record"]
    assert rec["export_time_confidence"] == "high" and rec["export_time_confirmed_at_ms"]
    back = api.call("PATCH", f"/imports/{rec['import_id']}/export-time", {"revert": True})
    assert back["import_record"]["export_time_source"] == "file_mtime"


# ---- one scope for every windowed count --------------------------------------------------------


def test_windowed_counts_follow_the_effective_variant(api: Api) -> None:
    a, da = api.add(_msg(1), _msg(2), _msg(3, text="甲"), _msg(4, day=1))
    b, _ = api.add(_msg(1, day=1), _msg(3, text="乙"), _msg(4))
    ds = api.dataset([a, b], end_ts_ms=BASE + DAY - 1)
    shown = api.texts(ds)
    assert set(shown) == {"2", "3", "4"}

    h = api.call("GET", f"/datasets/{ds}/history")
    counts = h["counts"]
    assert counts["unique_message_count"] == h["unique_message_count"] == 3
    # 3 and 4 are in both files; both files' copies of 1 are left out by the window.
    assert counts["parsed_record_count"] == 5
    assert counts["duplicate_record_count"] == h["overlapped_message_count"] == 2
    assert h["window_excluded_record_count"] == 2
    audit = api.call("GET", f"/datasets/{ds}/history/conflicts")
    assert h["conflict_message_count"] == 2
    assert sum(audit["totals"][k] for k in ("message_fact", "field_completion")) == 2
    assert sum(c["effective_count"] for c in h["contributions"]) == 3
    assert h["overlaps"][0]["shared_count"] == 2

    other = api.dataset([a], end_ts_ms=BASE + DAY - 1)
    for x, y in ((ds, da), (ds, other), (other, ds)):
        res = api.call("POST", "/compare/datasets", {"dataset_a": x, "dataset_b": y})
        assert res["shared_message_count"] == len(set(api.texts(x)) & set(api.texts(y)))


@pytest.mark.parametrize(
    ("wa", "wb", "level"),
    [
        ({}, {}, "ok"),
        ({"start_ts_ms": BASE}, {"start_ts_ms": BASE}, "ok"),
        ({"start_ts_ms": BASE}, {}, "info"),
        ({"start_ts_ms": BASE}, {"start_ts_ms": BASE + DAY}, "info"),
        ({"start_ts_ms": BASE}, {"end_ts_ms": BASE + 3 * DAY}, "info"),
    ],
)
def test_filters_check_compares_real_bounds(
    api: Api, wa: dict[str, int], wb: dict[str, int], level: str
) -> None:
    a, _ = api.add(_msg(1), _msg(2, day=1), _msg(3, day=2))
    pair = {"dataset_a": api.dataset([a], **wa), "dataset_b": api.dataset([a], **wb)}
    checks = api.call("POST", "/compare/datasets", pair)["checks"]
    assert next(c for c in checks if c["code"] == "FILTERS")["level"] == level


# ---- thread safety -----------------------------------------------------------------------------


def test_only_the_codec_owns_zstd_contexts() -> None:
    root = Path(codec.__file__).resolve().parent.parent
    users = [p.name for p in root.rglob("*.py") if "zstandard" in p.read_text(encoding="utf-8")]
    assert users == ["codec.py"]


def test_zstd_contexts_are_per_thread_under_load() -> None:
    workers = 8
    barrier = Barrier(workers)
    payloads = [{"n": i, "text": f"合成{i}" * 4000} for i in range(16)]
    blobs = [codec.compress_json(p) for p in payloads]

    def work(_: int) -> int:
        barrier.wait()
        for _round in range(40):
            for payload, blob in zip(payloads, blobs, strict=True):
                assert codec.decompress_json(blob) == payload
                assert codec.decompress_json(codec.compress_json(payload)) == payload
        return id(codec._ZSTD.decompressor)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        assert len(set(pool.map(work, range(workers)))) == workers


def test_concurrent_reads_match_serial_reads(api: Api) -> None:
    rows = [_msg(i, uid=i % 4 + 1, day=i % 40, text=f"第{i}条测试内容") for i in range(1, 241)]
    _, ds = api.add(*rows)
    requests: list[tuple[str, str, Any]] = [
        ("POST", "/compare/periods", {"dataset_id": ds}),
        ("GET", f"/datasets/{ds}/summary", None),
        ("GET", f"/datasets/{ds}/messages", None),
        ("GET", f"/datasets/{ds}/history", None),
    ]
    serial = [api.call(*r) for r in requests]
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda i: api.call(*requests[i % 4]), range(48)))
    assert all(res == serial[i % 4] for i, res in enumerate(results))
