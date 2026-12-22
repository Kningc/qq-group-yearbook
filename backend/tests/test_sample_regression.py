"""Env-var gated read-only regression test against external real QCE export sample.

NEVER copies real chat logs, names, accounts, or images into the repository.
NEVER modifies the external sample directory (strictly read-only).
Enable locally with:
    QCE_REAL_SAMPLE_DIR=/path/to/chunked_jsonl pytest backend/tests/test_sample_regression.py
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx
import orjson
import pytest
from app.config import AppConfig
from app.container import build_container
from app.domain.enums import (
    AvailabilityStatus,
    ExportTimeSource,
    InteractionScope,
    LexiconRuleType,
    TimeConfidence,
)
from app.domain.recap_models import RecapPrivacyOptions
from app.main import create_app
from app.measure.context import MeasureFilter
from fastapi.testclient import TestClient
from PIL import Image

SAMPLE_DIR = os.environ.get("QCE_REAL_SAMPLE_DIR")


@pytest.mark.skipif(not SAMPLE_DIR, reason="QCE_REAL_SAMPLE_DIR not set")
def test_external_real_sample_readonly_baseline(tmp_path: Path) -> None:
    assert SAMPLE_DIR is not None
    sample_path = Path(SAMPLE_DIR)
    assert sample_path.is_dir(), f"Sample directory not found: {sample_path}"

    container = build_container(AppConfig(data_dir=tmp_path / "readonly_verify_db"))
    probe = container.import_service.probe_source(str(sample_path))
    assert probe.export_time.source == ExportTimeSource.PARSED_FROM_DIR_NAME
    assert probe.export_time.confidence == TimeConfidence.INFERRED

    res = container.import_service.import_source(str(sample_path))
    ds_id = res.dataset.dataset_id
    counts = res.counts

    # 1. Exact six-layer count baseline
    assert counts.input_record_count == 20_109
    assert counts.parsed_record_count == 20_109
    assert counts.malformed_record_count == 0
    assert counts.duplicate_record_count == 0
    assert counts.unique_message_count == 20_109
    assert counts.valid_message_count == 20_091
    assert counts.text_elem_message_count == 16_833
    assert counts.markdown_elem_message_count == 53
    assert counts.analyzable_text_message_count == 16_834

    # 2. Full L1 metrics before confirming bot candidate
    ev_before, _ = container.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(
            interaction_scope=InteractionScope.HUMAN_ONLY,
            timezone="Asia/Shanghai",
        ),
        include_local_assets=True,
        use_cache=False,
    )

    ov = ev_before["group.overview"].result.data
    assert ov is not None
    assert ov["active_days"] == 91
    assert ov["span_calendar_days"] == 100
    assert ov["speaker_count"] == 22

    daily = ev_before["time.daily"].result.data
    assert daily is not None
    assert daily["active_days"] == 91
    assert daily["span_calendar_days"] == 100
    assert daily["busiest_day"]["count"] == 667
    assert daily["busiest_minute"]["count"] == 21

    media = ev_before["media.overview"].result.data
    assert media is not None
    assert media["image_msg_count"] == 2_272
    assert media["photo_elem_count"] == 1_437
    assert media["sticker_elem_count"] == 893
    assert media["video"]["duration_availability"] == AvailabilityStatus.MISSING_FIELD.value

    social_before = ev_before["social.interactions"].result.data
    assert social_before is not None
    assert social_before["partition"]["all"] == 1_419
    assert social_before["partition"]["human_only"] == 1_419
    assert social_before["partition"]["bot_human"] == 0
    assert social_before["partition"]["bot_bot"] == 0
    assert social_before["reconciliation_ok"] is True

    # 3. Class-B local resources/ three-ratio coverage assertions
    qa_local = ev_before["qa.local_assets"].result.data
    assert qa_local is not None
    st_cov = qa_local["sticker"]
    assert st_cov["send_hit"] == 705
    assert st_cov["send_total"] == 893
    assert round(st_cov["send_coverage_rate"] * 100, 1) == 78.9
    assert st_cov["unique_md5_hit"] == 93
    assert st_cov["unique_md5_total"] == 195
    assert round(st_cov["unique_md5_coverage_rate"] * 100, 1) == 47.7
    assert st_cov["top_n_hit"] == 10
    assert st_cov["top_n_total"] == 10

    ph_cov = qa_local["photo"]
    assert ph_cov["send_hit"] == 393
    assert ph_cov["send_total"] == 1_437
    assert round(ph_cov["send_coverage_rate"] * 100, 1) == 27.3
    assert ph_cov["unique_md5_hit"] == 390
    assert ph_cov["unique_md5_total"] == 1_393
    assert round(ph_cov["unique_md5_coverage_rate"] * 100, 1) == 28.0
    assert ph_cov["top_n_hit"] == 0
    assert ph_cov["top_n_total"] == 10

    # 4. Confirm auto-detected bot candidate(s) and check four-way partition
    members = container.import_service.list_group_members(res.group.group_id)
    bot_candidates = [m for m in members if m.is_bot_candidate]
    assert len(bot_candidates) >= 1
    container.workbench_service.confirm_bots(
        res.group.group_id,
        {bc.member_key: True for bc in bot_candidates},
    )

    ev_after_bot, _ = container.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(
            interaction_scope=InteractionScope.HUMAN_ONLY,
            timezone="Asia/Shanghai",
        ),
        include_local_assets=True,
    )
    social_after = ev_after_bot["social.interactions"].result.data
    assert social_after is not None
    assert social_after["partition"] == {
        "all": 1_419,
        "human_only": 1_355,
        "bot_human": 64,
        "bot_bot": 0,
    }
    assert social_after["reconciliation_ok"] is True

    # Real sample same-second inversion count & exact bot_human search parity (64 msgs)
    qa_diag = ev_after_bot["qa.diagnostics"].result.data
    assert qa_diag is not None
    assert qa_diag["out_of_order_same_second_count"] == 1
    bh_search = container.workbench_service.search_dataset(
        ds_id, interaction_scope=InteractionScope.BOT_HUMAN
    )
    assert bh_search.total == 64

    # 5. Simulate deleting resources/ (point temp DB resource_root to empty dir, sample untouched!)
    empty_res = tmp_path / "empty_resources"
    empty_res.mkdir()
    with container.db.transaction() as conn:
        conn.execute("UPDATE imports SET resource_root = ?", (str(empty_res),))

    ev_no_res, _ = container.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(
            interaction_scope=InteractionScope.HUMAN_ONLY,
            timezone="Asia/Shanghai",
        ),
        include_local_assets=True,
        use_cache=False,
    )
    class_a_ids = (
        "group.overview",
        "qa.diagnostics",
        "time.rhythm",
        "time.daily",
        "life.activity",
        "msg.structure",
        "msg.latency",
        "rec.records",
        "social.interactions",
        "media.overview",
        "emote.overview",
        "person.profiles",
    )
    for mid in class_a_ids:
        assert ev_no_res[mid].result.model_dump() == ev_after_bot[mid].result.model_dump(), mid

    qa_no_res = ev_no_res["qa.local_assets"].result.data
    assert qa_no_res is not None
    assert qa_no_res["sticker"]["send_hit"] == 0
    assert qa_no_res["photo"]["send_hit"] == 0

    # 6. Zero remark across DB, presented members, and offline HTML preview
    manifest = orjson.loads((sample_path / "manifest.json").read_bytes())
    raw_remarks: set[str] = set()
    legit_names: set[str] = set()
    for chunk in manifest["chunked"]["chunks"]:
        chunk_file = sample_path / chunk["relativePath"]
        with chunk_file.open("rb") as fh:
            for line in fh:
                if not line.strip():
                    continue
                obj = orjson.loads(line)
                sender = obj.get("sender") or {}
                rem = str(sender.get("remark") or "").strip()
                if rem:
                    raw_remarks.add(rem)
                for k in ("groupCard", "nickname", "title"):
                    val = str(sender.get(k) or "").strip()
                    if val:
                        legit_names.add(val)

    remark_only = {r for r in raw_remarks if r not in legit_names}
    assert len(remark_only) > 0, "Expected real sample to contain distinct remark-only strings"

    with container.db.read_connection() as conn:
        cols = [str(r["name"]) for r in conn.execute("PRAGMA table_info(members)").fetchall()]
        assert "remark" not in cols
        for table in ("members", "member_observations", "groups", "imports"):
            for row in conn.execute(f"SELECT * FROM {table}").fetchall():
                serialized = json.dumps(dict(row), ensure_ascii=False)
                for rem in remark_only:
                    assert rem not in serialized

    html_preview = container.workbench_service.export_preview_html(ds_id)
    for rem in remark_only:
        assert rem not in html_preview

    # 7. Full real-sample verification (restoring original resource_root first)
    with container.db.transaction() as conn:
        conn.execute("UPDATE imports SET resource_root = ?", (probe.resource_root,))

    # word/topic/meme + lexicon mutation keeps L1 100% cache hit & 0 change
    ev_l1_warm, _ = container.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert (
        ev_l1_warm["group.overview"].cache_hit is False or ev_l1_warm["group.overview"].result.data
    )
    ev_l1_hit, _ = container.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert ev_l1_hit["group.overview"].cache_hit is True
    assert ev_l1_hit["social.interactions"].cache_hit is True

    ev_word, _ = container.workbench_service.evaluate_metrics(ds_id, domain="word")
    ev_topic, _ = container.workbench_service.evaluate_metrics(ds_id, domain="topic")
    ev_meme, _ = container.workbench_service.evaluate_metrics(ds_id, domain="meme")
    assert ev_word["word.overview"].result.availability == AvailabilityStatus.OK
    assert ev_word["word.habit"].result.availability == AvailabilityStatus.OK
    assert ev_topic["topic.trends"].result.availability == AvailabilityStatus.OK
    assert ev_topic["topic.trends"].result.data["proper"]["sufficient_corpus"] is True
    assert ev_meme["meme.overview"].result.availability == AvailabilityStatus.OK

    # Lexicon add + undo -> L1 stays 100% cache_hit=True!
    container.lexicon_memory_service.add_rule(
        res.group.group_id, rule_type=LexiconRuleType.MERGE, source_term="星灯社"
    )
    ev_l1_after_lex, _ = container.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert ev_l1_after_lex["group.overview"].cache_hit is True
    assert ev_l1_after_lex["social.interactions"].cache_hit is True
    container.lexicon_memory_service.undo_last(res.group.group_id)

    # three-scope network (reconciliation + 22 speakers / 21 human speakers) & evolution
    net_all = container.network_service.get_network(ds_id, interaction_scope=InteractionScope.ALL)
    net_human = container.network_service.get_network(
        ds_id, interaction_scope=InteractionScope.HUMAN_ONLY
    )
    assert net_all.reconciliation_ok is True
    assert net_all.partition == {"all": 1_419, "human_only": 1_355, "bot_human": 64, "bot_bot": 0}
    assert net_all.summary["node_count"] == 22
    assert net_human.summary["node_count"] == 21
    assert net_human.summary["community_count"] >= 1

    evo = container.network_service.get_evolution(
        ds_id, interaction_scope=InteractionScope.HUMAN_ONLY
    )
    assert evo.evolution.availability == AvailabilityStatus.OK
    assert evo.evolution.granularity == "monthly"
    assert len(evo.evolution.touched_months) == 4  # 100-day sample touches 4 calendar months
    assert len(evo.evolution.complete_months) == 2  # 2 complete calendar months compared
    # All four months are shown; the first and last say how many days they cover.
    assert [(p["covered_days"], p["is_complete"]) for p in evo.evolution.periods] == [
        (18, False),
        (31, True),
        (30, True),
        (21, False),
    ]

    # events, timelines, highlights, segmentation, behavior 4-letter card, real sticker thumb
    events_rep = container.events_media_service.get_events(ds_id)
    assert events_rep.availability == AvailabilityStatus.OK
    assert len(events_rep.events) >= 1

    hl_pool = container.events_media_service.get_highlight_candidates(ds_id)
    assert hl_pool.availability == AvailabilityStatus.OK
    assert len(hl_pool.candidates) >= 1

    tl_res = container.events_media_service.get_timelines(ds_id, kind="all")
    assert len(tl_res.data["stickers"]) >= 1

    ev_seg, _ = container.workbench_service.evaluate_metrics(
        ds_id, metric_ids=["time.segmentation"]
    )
    assert ev_seg["time.segmentation"].result.availability == AvailabilityStatus.OK

    ev_play, _ = container.workbench_service.evaluate_metrics(ds_id, domain="play")
    assert ev_play["play.behavior_card"].result.availability == AvailabilityStatus.OK

    # Real Top-10 sticker local thumbnail rendering (10/10 hit in real sample!)
    top_stickers = ev_after_bot["emote.overview"].result.data["pack"]["top_stickers"][:10]
    rendered_thumbs = 0
    for st in top_stickers:
        art = container.events_media_service.get_safe_asset_thumbnail(
            res.group.group_id, str(st["md5"])
        )
        if art is not None and len(art.data) > 0:
            rendered_thumbs += 1
    assert rendered_thumbs == 10

    # Zero remark leakage across presented outputs (network, events, highlights, timelines)
    serialized = json.dumps(
        {
            "net_members": {k: str(v.display_name) for k, v in net_all.members.items()},
            "ev_msgs": {k: v.rendered_text for k, v in events_rep.core_messages_by_id.items()},
            "hl_titles": [c.title for c in hl_pool.candidates],
        },
        ensure_ascii=False,
    )
    for rem in remark_only:
        assert rem not in serialized

    # 8. Recap Studio real-sample regression (100-day stage adaptation, Top-10 sticker embed,
    #    freeze 9-pin immutability, 4-format offline exports, and 0 remark leakage)
    plan_off = container.studio_service.create_plan(
        ds_id,
        theme_id="yearbook",
        privacy_options=RecapPrivacyOptions(
            embed_stickers=False,
            enable_personal_views=True,
            interaction_scope=InteractionScope.HUMAN_ONLY,
        ),
    )
    assert plan_off.period_mode == "stage"
    annual_mod = next(m for m in plan_off.modules if m.id == "annual-comparison")
    assert annual_mod.auto_omitted is True and annual_mod.enabled is False
    prev_off = container.studio_service.build_plan_preview(plan_off.plan_id)
    assert prev_off.bundle.embedded_assets == {}
    assert prev_off.bundle.embedded_asset_bytes == 0

    plan_on = container.studio_service.create_plan(
        ds_id,
        theme_id="yearbook",
        privacy_options=RecapPrivacyOptions(
            embed_stickers=True,
            sticker_max_px=128,
            embed_max_total_bytes=1_500_000,
            enable_personal_views=True,
            interaction_scope=InteractionScope.HUMAN_ONLY,
        ),
    )
    frozen_real = container.studio_service.freeze_plan(ds_id, plan_on.plan_id)
    assert frozen_real.status.value == "frozen"
    prev_on = container.studio_service.build_plan_preview(frozen_real.plan_id)
    assert len(prev_on.bundle.embedded_assets) >= 10
    assert 0 < prev_on.bundle.embedded_asset_bytes <= 1_500_000
    assert len(prev_on.bundle.personal_bundles) >= 1

    _, real_html = container.studio_service.export_plan_html(frozen_real.plan_id)
    assert "Content-Security-Policy" in real_html
    _, real_zip = container.studio_service.export_plan_zip(frozen_real.plan_id)
    with zipfile.ZipFile(io.BytesIO(real_zip)) as zf:
        znames = zf.namelist()
        assert "index.html" in znames
        assert "data/bundle.json" in znames
        assert "members/index.html" in znames
        assert sum(1 for n in znames if n.startswith("assets/stickers/")) >= 10
        real_bundle_json = zf.read("data/bundle.json").decode("utf-8")

    _, real_group_png = container.studio_service.export_plan_poster(
        frozen_real.plan_id, scope="group", preset_id="group-card"
    )
    assert real_group_png[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(io.BytesIO(real_group_png)) as im:
        assert im.size == (1080, 1440)

    _, real_personal_png = container.studio_service.export_plan_poster(
        frozen_real.plan_id,
        scope="personal",
        person_id=str(prev_on.bundle.personal_bundles[0]["personId"]),
    )
    assert real_personal_png[:8] == b"\x89PNG\r\n\x1a\n"

    # Full-pipeline zero remark leakage across the HTML and ZIP bundle
    for rem in remark_only:
        assert rem not in real_html
        assert rem not in real_bundle_json


@pytest.mark.skipif(not SAMPLE_DIR, reason="QCE_REAL_SAMPLE_DIR not set")
def test_external_real_sample_period_explanation(tmp_path: Path) -> None:
    """Exact closure, count-exact drilldown, and zero remark on the real sample."""
    assert SAMPLE_DIR is not None
    app = create_app(AppConfig(data_dir=tmp_path / "readonly_m4_db"))
    remarks: set[str] = set()
    public: set[str] = set()
    for chunk in sorted(Path(SAMPLE_DIR).rglob("*.jsonl")):
        with chunk.open("rb") as fh:
            for line in fh:
                sender = orjson.loads(line).get("sender") or {}
                remarks.add(str(sender.get("remark") or ""))
                public |= {str(sender.get(k) or "") for k in ("nickname", "groupCard", "name")}
    # A remark that equals a public name, or a trivially short one, cannot prove a leak.
    secrets = {r for r in remarks - public if len(r) >= 2}
    assert secrets, "Expected distinct remark-only strings in the real sample"

    with TestClient(app) as client:

        def post(url: str, body: dict[str, Any]) -> dict[str, Any]:
            res = client.post(url, json=body)
            assert res.status_code == 200, res.json()["error"]["code"]
            structure = orjson.dumps({k: v for k, v in res.json().items() if k != "items"}).decode()
            assert '"remark"' not in res.text
            leaked = sum(f'"{s}"' in structure for s in secrets)
            assert leaked == 0, f"{leaked} remark values leaked"
            out: dict[str, Any] = res.json()
            return out

        imp = post("/api/imports", {"source_path": SAMPLE_DIR})
        ds, gid = imp["dataset"]["dataset_id"], imp["group"]["group_id"]
        candidates = [
            {"member_key": m["member_key"], "is_bot_confirmed": True}
            for m in client.get(f"/api/groups/{gid}/members").json()
            if m["is_bot_candidate"]
        ]
        post(f"/api/groups/{gid}/bots/confirm", {"confirmations": candidates})

        opts = client.get("/api/compare/periods/options", params={"dataset_id": ds}).json()
        assert opts["coverage_days"] == 100
        assert opts["complete_months"] == ["2026-10", "2026-11"]

        interactions: dict[tuple[str, str], int] = {}
        for preset in ("halves", "adjacent_months"):
            for scope in ("all", "human_only", "bot_human"):
                started = time.perf_counter()
                body = post(
                    "/api/compare/periods",
                    {"dataset_id": ds, "preset": preset, "interaction_scope": scope},
                )
                assert time.perf_counter() - started < 5.0
                metrics = {m["key"]: m for m in body["metrics"]}
                volume = metrics["valid_message_count"]
                exp = body["explanation"]
                assert exp["availability"] == "OK"
                for name, key in (("total", "valid_message_count"), ("per_capita", "per_capita")):
                    dec = exp[name]
                    closed = math.fsum(g["contribution"] for g in dec["groups"])
                    assert abs(closed - metrics[key]["delta"]) < 1e-9
                    assert abs(dec["residual"]) < 1e-9
                for axis in ("hours", "weekdays"):
                    assert sum(b["delta"] for b in body[axis]["buckets"]) == volume["delta"]
                for side in ("a", "b"):
                    parts = sum(c[f"count_{side}"] for c in body["composition"])
                    assert parts == volume[f"value_{side}"]
                interactions[(preset, scope)] = (
                    metrics["interaction_total"]["value_a"]
                    + metrics["interaction_total"]["value_b"]
                )
                if scope == "bot_human":
                    continue

                def total(side: str, *, _b: dict[str, Any] = body, **sel: Any) -> int:
                    period = _b[f"period_{side}"]
                    found = post(
                        "/api/compare/evidence",
                        {
                            "dataset_id": ds,
                            "start_ts_ms": period["start_ts_ms"],
                            "end_ts_ms": period["end_ts_ms"],
                            "interaction_scope": _b["interaction_scope"],
                            "limit": 1,
                            **sel,
                        },
                    )
                    return int(found["total"])

                term = exp["topics"]["rising"][0]
                assert total("b", term=term["term"]) == term["count_b"]
                pair = exp["network"]["decreased_pairs"][0]
                keys = [pair["member_a"], pair["member_b"]]
                assert total("a", pair=keys) == pair["count_a"]
                top = exp["total"]["groups"][0]["top_members"][0]
                assert total("a", member_key=top["member_key"]) == top["value_a"]
                peak = body["hours"]["top_decrease"][0]
                assert total("a", hour=peak) == body["hours"]["buckets"][peak]["count_a"]

        # Both halves cover every day, so scoped interactions add up to the baseline.
        halves = {s: interactions[("halves", s)] for s in ("all", "human_only", "bot_human")}
        assert halves == {"all": 1419, "human_only": 1355, "bot_human": 64}

        # A dataset windowed to the first half reports itself as a same-group, shared sample.
        first = post("/api/compare/periods", {"dataset_id": ds})["period_a"]
        window = post(
            "/api/datasets",
            {
                "group_id": gid,
                "name": "first-half",
                "import_ids": [imp["import_record"]["import_id"]],
                "start_ts_ms": first["start_ts_ms"],
                "end_ts_ms": first["end_ts_ms"],
            },
        )["dataset_id"]
        cross = post("/api/compare/datasets", {"dataset_a": ds, "dataset_b": window})
        assert cross["same_group"] is True and cross["shared_import_count"] == 1
        assert cross["overlap_days"] == 50
        assert "member_key" not in orjson.dumps(cross).decode()

        # The directory-name time is only inferred, so no ordering is ever claimed.
        obs = client.get(f"/api/datasets/{ds}/history/observations").json()
        assert obs["mode"] == "single_import"
        assert all(t["transitions"] == [] for t in obs["tracks"])


@pytest.mark.skipif(not SAMPLE_DIR, reason="QCE_REAL_SAMPLE_DIR not set")
def test_external_real_sample_preview_stays_local(tmp_path: Path) -> None:
    """Build real previews, scan them for identity leaks, and prove nothing is ever sent."""
    assert SAMPLE_DIR is not None
    sample = Path(SAMPLE_DIR)
    remarks: set[str] = set()
    public: set[str] = set()
    accounts: set[str] = set()
    urls: set[str] = set()
    typed: list[str] = []
    for chunk in sorted((sample / "chunks").glob("*.jsonl")):
        for line in chunk.read_bytes().splitlines():
            record = orjson.loads(line)
            sender = record.get("sender") or {}
            remarks.add(str(sender.get("remark") or "").strip())
            public |= {str(sender.get(k) or "").strip() for k in ("groupCard", "nickname")}
            accounts |= {str(sender.get(k) or "").strip() for k in ("uid", "uin")}
            for elem in (record.get("content") or {}).get("elements") or []:
                if elem.get("type") in {"text", "markdown"}:
                    body = str((elem.get("data") or {}).get("text") or "")
                    typed.append(body)
                    urls |= {w for w in body.split() if "://" in w and "?" in w}
    # A remark people also type in chat, or one equal to a public name, cannot prove a leak.
    everything_typed = "\n".join(typed)
    secrets = {r for r in remarks - public if len(r) >= 2 and r not in everything_typed}
    names = {n for n in public if len(n) >= 3 and not n.isascii()}
    accounts = {a for a in accounts if len(a) >= 5}
    assert secrets and names and accounts

    def _never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the real sample must never leave this machine")

    app = create_app(AppConfig(data_dir=tmp_path / "m5"), ai_transport=httpx.MockTransport(_never))
    with TestClient(app) as client:

        def call(method: str, url: str, **kwargs: Any) -> Any:
            res = client.request(method, url, **kwargs)
            assert res.status_code == 200, res.text[:300]
            return res.json()

        imp = call("POST", "/api/imports", json={"source_path": str(sample)})
        ds = imp["dataset"]["dataset_id"]
        url = f"/api/datasets/{ds}/ai/preview"
        # Off by default: no preview, no request.
        off = client.post(url, json={"mode": "mapreduce"})
        assert off.json()["error"]["code"] == "AI_DISABLED"

        call("PATCH", "/api/ai/config", json={"enabled": True, "max_budget_tokens": 120_000})
        for slot in ("microcopy", "map", "reduce", "ondemand"):
            body = {"base_url": "https://never.invalid/v1", "model": "none"}
            call("PATCH", f"/api/ai/config/slots/{slot}", json=body)

        metrics_before = call("GET", f"/api/datasets/{ds}/metrics/all")["metrics"]
        events = call("GET", f"/api/datasets/{ds}/events")["events"]
        started = time.perf_counter()
        job = call("POST", url, json={"mode": "mapreduce", "awards": True, "theatre": True})
        assert time.perf_counter() - started < 20.0
        event = {"mode": "ondemand", "target": "event", "event_id": events[0]["event_id"]}
        compare = {"mode": "ondemand", "target": "compare", "preset": "halves"}
        jobs = [job, *(call("POST", url, json=b) for b in (event, compare, {"mode": "microcopy"}))]

        coverage = job["coverage"]
        assert coverage["total_messages"] == 20_091
        assert coverage["total_days"] == 91
        read = sum(b["coverage"]["read_messages"] for b in job["batches"])
        assert coverage["read_messages"] == read > 1_000
        assert coverage["coverage_ratio"] == round(read / 20_091, 6)
        assert {"事件回放", "名场面", "普通日"} <= set(coverage["by_kind"])
        cost = sum(b["est_input_tokens"] + b["max_output_tokens"] for b in job["batches"])
        assert cost <= job["max_budget_tokens"] == 120_000
        for reading in jobs[1:3]:
            assert 50 <= reading["coverage"]["read_messages"] <= 300

        lines = 0
        for j in jobs:
            for b in j["batches"]:
                path = f"/api/ai/jobs/{j['job_id']}/batches/{b['batch_id']}"
                user = call("GET", path)["request_body"]["messages"][1]["content"]
                lines += user.count("\n[m")
                # Report counts only: a failure message must not print real chat data.
                assert sum(s in user for s in secrets) == 0, "remark in a request"
                assert sum(n in user for n in names) == 0, "member name in a request"
                assert sum(a in user for a in accounts) == 0, "account in a request"
                assert sum(u in user for u in urls) == 0, "url parameters in a request"
                digits = re.sub(r"\[m\d{4} \d\d-\d\d \d\d:\d\d\]|\d{4}-\d\d(-\d\d)?", "", user)
                assert re.search(r"(?<!\d)\d(?:[ \t\-]?\d){6,}(?!\d)", digits) is None
        assert lines > 1_000

        # Without a confirmation the job cannot start, and no statistic has moved.
        refused = client.post(f"/api/datasets/{ds}/ai/run", json={"job_id": job["job_id"]})
        assert refused.json()["error"]["code"] == "UNVERIFIED_AI_DISPATCH"
        after = call("GET", f"/api/datasets/{ds}/metrics/all")["metrics"]
        assert {k: m["data"] for k, m in after.items()} == {
            k: m["data"] for k, m in metrics_before.items()
        }
        print(f"\nM5 sample: {json.dumps(coverage, ensure_ascii=False)} lines={lines}")
