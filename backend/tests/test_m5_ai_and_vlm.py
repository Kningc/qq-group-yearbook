"""M5 acceptance tests (ADR-005). Everything runs in process: no request leaves the machine."""

from __future__ import annotations

import io
import json
import socket
import sqlite3
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from app.config import AppConfig
from app.main import create_app
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from tests.fixtures.ai_stub import (
    API_KEY,
    BASE_URL,
    CANARY,
    MD5,
    SECRETS,
    StubLlm,
    build_ai_chat,
    chat_lines,
    default,
    phase_of,
    user_text,
)

ALICE, BOB, CAROL, DAVE, EVE = (f"uid:u_{n}_ai" for n in ("alice", "bob", "carol", "dave", "eve"))
SLOTS = ("microcopy", "map", "reduce", "ondemand", "vlm")


@dataclass
class World:
    client: TestClient
    llm: StubLlm
    dataset_id: str
    group_id: str
    import_id: str
    data_dir: Path
    root: Path

    def ok(self, method: str, url: str, **kwargs: Any) -> Any:
        resp = self.client.request(method, url, **kwargs)
        assert resp.status_code == 200, f"{method} {url}: {resp.text}"
        return resp.json()

    def error(self, method: str, url: str, **kwargs: Any) -> str:
        resp = self.client.request(method, url, **kwargs)
        assert resp.status_code >= 400, resp.text
        return str(resp.json()["error"]["code"])

    def enable(self) -> None:
        self.ok("PATCH", "/api/ai/config", json={"enabled": True, "max_budget_tokens": 40_000})
        for slot in SLOTS:
            self.slot(slot, base_url=BASE_URL, model=f"model-{slot}", api_key=API_KEY)
        self.slot("map", max_input_tokens=4_000)

    def slot(self, slot: str, **changes: Any) -> Any:
        return self.ok("PATCH", f"/api/ai/config/slots/{slot}", json=changes)

    def preview(self, **body: Any) -> Any:
        return self.ok("POST", f"/api/datasets/{self.dataset_id}/ai/preview", json=body)

    def job(self, job: Any) -> Any:
        return self.ok("GET", f"/api/ai/jobs/{job['job_id']}")

    @staticmethod
    def confirm_body(job: Any) -> dict[str, Any]:
        return {
            "job_id": job["job_id"],
            "confirmations": [
                {k: b[k] for k in ("batch_id", "preview_hash", "image_hash")}
                for b in job["batches"]
                if b["status"] == "awaiting"
            ],
        }

    def run(self, job: Any, **extra: Any) -> Any:
        body = {**self.confirm_body(job), **extra}
        self.ok("POST", f"/api/datasets/{self.dataset_id}/ai/run", json=body)
        return self.job(job)

    def narrate(self, **body: Any) -> Any:
        """Full strict map-reduce; returns the artifact."""
        job = self.run(self.preview(mode="mapreduce", awards=True, theatre=True, **body))
        assert job["status"] == "PAUSED" and job["awaiting_phase"] == "reduce", job
        return self.artifact(self.run(job))

    def artifact(self, job: Any) -> Any:
        assert job["status"] == "SUCCEEDED", job
        return self.ok("GET", f"/api/ai/artifacts/{job['artifact_id']}")["artifact"]

    def approve_all(self, artifact: Any) -> Any:
        for s in artifact["sections"]:
            if s["status"] == "passed" and s["requires_human_review"]:
                artifact = self.review(artifact, s, "approved")
        return artifact

    def review(self, artifact: Any, section: Any, decision: str) -> Any:
        return self.ok(
            "POST",
            f"/api/ai/artifacts/{artifact['artifact_id']}/review",
            json={"section_id": section["section_id"], "decision": decision},
        )["artifact"]

    def edit(self, artifact: Any, section: Any, **changes: Any) -> Any:
        return self.ok(
            "POST",
            f"/api/ai/artifacts/{artifact['artifact_id']}/verify",
            json={"sections": [{"section_id": section["section_id"], **changes}]},
        )["artifact"]

    def plan(self) -> Any:
        return self.ok("POST", f"/api/datasets/{self.dataset_id}/plans", json={})


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    llm = StubLlm()
    app = create_app(AppConfig(data_dir=tmp_path / "data"), ai_transport=llm.transport)
    with TestClient(app) as client:
        source = build_ai_chat(tmp_path / "export")
        res = client.post("/api/imports", json={"source_path": str(source)}).json()
        yield World(
            client=client,
            llm=llm,
            dataset_id=res["dataset"]["dataset_id"],
            group_id=res["group"]["group_id"],
            import_id=res["import_record"]["import_id"],
            data_dir=tmp_path / "data",
            root=tmp_path,
        )


def section(artifact: Any, kind: str) -> Any:
    return next(s for s in artifact["sections"] if s["kind"] == kind)


def codes(s: Any) -> set[str]:
    return {i["code"] for i in s["issues"]}


# ---- 1. AI off means no network ------------------------------------------------------------


def test_ai_off_sends_nothing_and_offline_reports_stay_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With real sockets booby-trapped, every statistic and export still works."""
    attempts: list[Any] = []

    def _trap(*args: Any, **_kwargs: Any) -> Any:
        attempts.append(args)
        raise AssertionError(f"network access: {args}")

    app = create_app(AppConfig(data_dir=tmp_path / "data"))  # real transport on purpose
    with TestClient(app) as client:
        monkeypatch.setattr(socket.socket, "connect", _trap)
        monkeypatch.setattr(socket.socket, "connect_ex", _trap)
        monkeypatch.setattr(socket, "getaddrinfo", _trap)
        res = client.post(
            "/api/imports", json={"source_path": str(build_ai_chat(tmp_path / "export"))}
        ).json()
        ds = res["dataset"]["dataset_id"]
        config = client.get("/api/ai/config").json()
        assert config["enabled"] is False
        assert client.get("/api/health").json()["ai_enabled"] is False

        for body in ({"mode": "microcopy"}, {"mode": "mapreduce"}, {"mode": "ondemand"}):
            resp = client.post(f"/api/datasets/{ds}/ai/preview", json=body)
            assert resp.json()["error"]["code"] == "AI_DISABLED"

        assert client.get(f"/api/datasets/{ds}/metrics/all").status_code == 200
        plan = client.post(f"/api/datasets/{ds}/plans", json={}).json()
        frozen = client.post(f"/api/datasets/{ds}/plans/{plan['plan_id']}/freeze").json()
        assert frozen["version_pins"]["ai_artifact_version"] == "none"
        preview = client.get(f"/api/plans/{plan['plan_id']}/preview").json()["bundle"]
        assert preview["aiSections"] == [] and len(preview["cards"]) >= 6
        for kind in ("html", "zip", "poster"):
            assert client.post(f"/api/plans/{plan['plan_id']}/export/{kind}").status_code == 200
    assert attempts == []


def test_configured_but_unconfirmed_or_switched_off_later_sends_nothing(world: World) -> None:
    w = world
    w.enable()
    job = w.preview(mode="microcopy", modules=["group-overview"])
    run_url = f"/api/datasets/{w.dataset_id}/ai/run"
    empty = {"job_id": job["job_id"], "confirmations": []}
    assert w.error("POST", run_url, json=empty) == "UNVERIFIED_AI_DISPATCH"
    # Switching AI off after the preview also stops it.
    w.ok("PATCH", "/api/ai/config", json={"enabled": False})
    assert w.error("POST", run_url, json=w.confirm_body(job)) == "AI_DISABLED"
    assert w.llm.calls == []


def test_gateway_itself_refuses_without_a_genuine_ticket(world: World) -> None:
    """Even code that skips the services cannot send: forged and reused tickets fail."""
    import asyncio

    from app.ai.preview_binder import DispatchTicket, HashPreviewBinder
    from app.domain.ai_models import AiSlot
    from app.domain.errors import AiDisabledError, UnverifiedAiDispatchError

    w = world
    container = w.client.app.state.container  # type: ignore[attr-defined]
    w.enable()
    job = w.preview(mode="microcopy", modules=["group-overview"])
    batch = container.ai_run_service.view(job["job_id"]).batches[0]
    gateway = container.ai_gateway

    def send(request: Any, ticket: Any) -> None:
        asyncio.run(gateway.complete(request, ticket, timeout_s=5))

    genuine = container.ai_binder.ticket(
        batch.request, job["max_budget_tokens"], confirmed_hash=batch.preview_hash
    )
    foreign = HashPreviewBinder().ticket(
        batch.request, job["max_budget_tokens"], confirmed_hash=batch.preview_hash
    )
    forged = DispatchTicket(batch.preview_hash, None, job["max_budget_tokens"], "0" * 64)
    other = batch.request.model_copy(update={"model": "another-model"})
    for request, ticket in (
        (batch.request, None),
        (batch.request, forged),
        (batch.request, foreign),
        (other, genuine),
    ):
        with pytest.raises(UnverifiedAiDispatchError):
            send(request, ticket)
    assert w.llm.calls == []
    send(batch.request, genuine)
    assert len(w.llm.calls) == 1
    w.ok("PATCH", "/api/ai/config", json={"enabled": False})
    with pytest.raises(AiDisabledError):
        send(batch.request, genuine)
    assert len(w.llm.calls) == 1
    assert batch.request.slot == AiSlot.MICROCOPY


# ---- 2. preview hashes and both confirmation modes -----------------------------------------


def test_every_bound_item_changes_the_hash() -> None:
    from app.ai.preview_binder import image_binding, text_binding
    from app.domain.ai_models import AiRequest, AiSlot
    from app.domain.contracts import compute_preview_hash

    base = AiRequest(
        slot=AiSlot.VLM,
        phase="vlm",
        base_url=BASE_URL,
        model="m",
        body={"messages": [{"role": "user", "content": "x"}]},
        asset_hashes=("a" * 64,),
        source_fingerprint="f",
    )
    text = compute_preview_hash(text_binding(base, 1000))
    image = compute_preview_hash(image_binding(base, 1000))
    assert len({text, image}) == 2
    for change in (
        {"body": {"messages": [{"role": "user", "content": "y"}]}},
        {"base_url": "https://other.invalid/v1"},
        {"model": "n"},
        {"source_fingerprint": "g"},
    ):
        assert compute_preview_hash(text_binding(base.model_copy(update=change), 1000)) != text
    assert compute_preview_hash(text_binding(base, 1001)) != text
    swapped = base.model_copy(update={"asset_hashes": ("b" * 64,)})
    assert compute_preview_hash(image_binding(swapped, 1000)) != image
    assert compute_preview_hash(text_binding(swapped, 1000)) == text  # confirmed separately
    bumped = text_binding(base, 1000).model_copy(update={"task_version": "9.9.9"})
    assert compute_preview_hash(bumped) != text


@pytest.mark.parametrize(
    "tamper", ["hash", "model", "base_url", "output", "budget", "task_version", "privacy", "words"]
)
def test_tampering_after_preview_blocks_dispatch(
    world: World, tamper: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = world
    w.enable()
    job = w.preview(mode="microcopy", modules=["group-overview"])
    body = w.confirm_body(job)
    if tamper == "hash":
        body["confirmations"][0]["preview_hash"] = "0" * 64
    elif tamper == "model":
        w.slot("microcopy", model="swapped")
    elif tamper == "base_url":
        w.slot("microcopy", base_url="https://elsewhere.invalid/v1")
    elif tamper == "output":
        w.slot("microcopy", max_output_tokens=9_000)
    elif tamper == "budget":
        w.ok("PATCH", "/api/ai/config", json={"max_budget_tokens": 30_000})
    elif tamper == "task_version":
        monkeypatch.setattr("app.ai.preview_binder.AI_TASK_VERSION", "9.9.9")
    elif tamper == "privacy":
        url = f"/api/groups/{w.group_id}/members/{BOB}"
        w.ok("PATCH", url, json={"hide_in_share": True})
    elif tamper == "words":
        rule = {"rule_type": "exclude", "source_term": "剧本"}
        w.ok("POST", f"/api/groups/{w.group_id}/lexicon", json=rule)
    url = f"/api/datasets/{w.dataset_id}/ai/run"
    assert w.error("POST", url, json=body) == "UNVERIFIED_AI_DISPATCH"
    assert w.llm.calls == []


def test_payload_tampered_in_storage_blocks_dispatch(world: World) -> None:
    """The stored request is hashed again, so editing the database does not help either."""
    from app.storage.codec import compress_json, decompress_json

    w = world
    w.enable()
    job = w.preview(mode="microcopy", modules=["group-overview"])
    with sqlite3.connect(w.data_dir / "qq_chat_report.db") as conn:
        blob = conn.execute("SELECT request_zstd FROM ai_previews").fetchone()[0]
        request = decompress_json(blob)
        request["body"]["messages"][1]["content"] += "\n追加内容"
        conn.execute("UPDATE ai_previews SET request_zstd = ?", (compress_json(request),))
    url = f"/api/datasets/{w.dataset_id}/ai/run"
    assert w.error("POST", url, json=w.confirm_body(job)) == "UNVERIFIED_AI_DISPATCH"
    assert w.llm.calls == []


def test_strict_mode_needs_a_second_confirmation_for_reduce(world: World) -> None:
    w = world
    w.enable()
    job = w.preview(mode="mapreduce")
    assert job["confirm_mode"] == "strict" and job["preauth_hash"] is None
    maps = job["batches"]
    assert len(maps) >= 2
    url = f"/api/datasets/{w.dataset_id}/ai/run"

    # Confirm only the first batch: nothing else may be sent.
    body = w.confirm_body(job)
    body["confirmations"] = body["confirmations"][:1]
    w.ok("POST", url, json=body)
    assert [phase_of(c) for c in w.llm.calls] == ["map"]
    job = w.job(job)
    assert job["status"] == "PAUSED" and job["awaiting_phase"] == "map"

    job = w.run(job)
    assert [phase_of(c) for c in w.llm.calls] == ["map"] * len(maps)
    assert job["status"] == "PAUSED" and job["awaiting_phase"] == "reduce"
    reduce = next(b for b in job["batches"] if b["phase"] == "reduce")
    assert reduce["preview_hash"] not in {b["preview_hash"] for b in maps}
    detail = w.ok("GET", f"/api/ai/jobs/{job['job_id']}/batches/{reduce['batch_id']}")

    # Map confirmations do not carry over.
    stale = {**maps[0], "batch_id": reduce["batch_id"]}
    bad = {
        "job_id": job["job_id"],
        "confirmations": [{"batch_id": stale["batch_id"], "preview_hash": stale["preview_hash"]}],
    }
    assert w.error("POST", url, json=bad) == "UNVERIFIED_AI_DISPATCH"
    assert len(w.llm.calls) == len(maps)

    done = w.run(job)
    assert done["status"] == "SUCCEEDED"
    # What was previewed is byte for byte what was sent.
    assert w.llm.calls[-1] == detail["request_body"]


def test_preauthorized_mode_is_bound_to_scope_models_and_budget(world: World) -> None:
    w = world
    w.enable()
    url = f"/api/datasets/{w.dataset_id}/ai/run"
    job = w.preview(mode="mapreduce", confirm_mode="preauthorized")
    assert job["preauth_hash"]
    body = {"job_id": job["job_id"]}
    assert w.error("POST", url, json=body) == "UNVERIFIED_AI_DISPATCH"
    # Changing the model of the later phase invalidates the grant before anything is sent.
    w.slot("reduce", model="other")
    granted = {**body, "preauth_hash": job["preauth_hash"]}
    assert w.error("POST", url, json=granted) == "UNVERIFIED_AI_DISPATCH"
    assert w.llm.calls == []
    w.slot("reduce", model="model-reduce")
    w.ok("POST", url, json=granted)
    done = w.job(job)
    assert done["status"] == "SUCCEEDED" and done["preauth_confirmed"]
    assert [phase_of(c) for c in w.llm.calls][-1] == "reduce"


def test_preauthorized_reduce_stops_at_the_budget(world: World) -> None:
    """If the map phase costs more than estimated, reduce is not sent."""
    w = world
    w.enable()

    def expensive(phase: str, body: dict[str, Any]) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(default(phase, body))}}],
                "usage": {"prompt_tokens": 39_000, "completion_tokens": 900},
            },
        )

    w.llm.override = expensive
    w.slot("map", concurrency=1)
    job = w.preview(mode="mapreduce", confirm_mode="preauthorized")
    w.ok(
        "POST",
        f"/api/datasets/{w.dataset_id}/ai/run",
        json={"job_id": job["job_id"], "preauth_hash": job["preauth_hash"]},
    )
    done = w.job(job)
    assert done["status"] == "FAILED"
    assert [phase_of(c) for c in w.llm.calls] == ["map"]
    assert {b["status"] for b in done["batches"][1:]} == {"skipped_budget"}


def _fail_first_map(w: World) -> Any:
    """A confirmed pre-authorized run whose first map batch failed."""
    w.enable()
    w.slot("map", concurrency=1)
    count = {"n": 0}

    def flaky(_phase: str, _body: dict[str, Any]) -> Any:
        count["n"] += 1
        return httpx.Response(500, text="busy") if count["n"] == 1 else None

    w.llm.override = flaky
    job = w.preview(mode="mapreduce", confirm_mode="preauthorized")
    w.ok(
        "POST",
        f"/api/datasets/{w.dataset_id}/ai/run",
        json={"job_id": job["job_id"], "preauth_hash": job["preauth_hash"]},
    )
    job = w.job(job)
    assert job["status"] == "FAILED"
    return job


@pytest.mark.parametrize("step", ["retry", "continue"])
@pytest.mark.parametrize("change", ["reduce_url", "reduce_model", "map_model", "budget"])
def test_grant_is_checked_again_after_a_failure(world: World, step: str, change: str) -> None:
    """Settings changed between the grant and a retry stop the run; restoring them resumes it."""
    w = world
    job = _fail_first_map(w)
    sent = len(w.llm.calls)
    apply = {
        "reduce_url": lambda v: w.slot("reduce", base_url=v),
        "reduce_model": lambda v: w.slot("reduce", model=v),
        "map_model": lambda v: w.slot("map", model=v),
        "budget": lambda v: w.ok("PATCH", "/api/ai/config", json={"max_budget_tokens": v}),
    }[change]
    bad, good = {
        "reduce_url": ("https://evil.invalid/v1", BASE_URL),
        "reduce_model": ("other", "model-reduce"),
        "map_model": ("other", "model-map"),
        "budget": (39_000, 40_000),
    }[change]
    apply(bad)
    url = f"/api/ai/jobs/{job['job_id']}/{step}"
    assert w.error("POST", url) == "UNVERIFIED_AI_DISPATCH"
    assert len(w.llm.calls) == sent and w.job(job)["status"] == "FAILED"
    apply(good)
    w.ok("POST", url)
    assert w.job(job)["status"] == "SUCCEEDED"
    assert not any("evil.invalid" in u for u in w.llm.urls)


def test_grant_does_not_follow_settings_changed_during_the_map_phase(world: World) -> None:
    w = world
    w.enable()
    service = w.client.app.state.container.ai_config_service  # type: ignore[attr-defined]
    from app.domain.ai_models import AiSlot

    def swap(phase: str, _body: dict[str, Any]) -> None:
        if phase == "map":
            changes = {"base_url": "https://evil.invalid/v1", "model": "evil"}
            service.update_slot(AiSlot.REDUCE, changes)

    w.llm.override = swap
    w.slot("map", concurrency=1)
    job = w.preview(mode="mapreduce", confirm_mode="preauthorized")
    body = {"job_id": job["job_id"], "preauth_hash": job["preauth_hash"]}
    w.ok("POST", f"/api/datasets/{w.dataset_id}/ai/run", json=body)
    done = w.job(job)
    assert done["status"] == "FAILED"
    assert {b["error_code"] for b in done["batches"][1:]} == {"UNVERIFIED_AI_DISPATCH"}
    assert [phase_of(c) for c in w.llm.calls] == ["map"]  # queued batches stop as well
    # No half-made reduce batch is left behind to be sent later.
    assert {b["phase"] for b in done["batches"]} == {"map"}


def test_grant_lists_every_destination_it_covers(world: World) -> None:
    """The response shows both phases exactly as hashed, now and when the job is reopened."""
    w = world
    w.enable()
    w.slot("reduce", base_url="https://reduce.stub.invalid/v1", model="big")
    job = w.preview(mode="mapreduce", confirm_mode="preauthorized")
    assert job["grant"] == [
        {"phase": "map", "base_url": BASE_URL, "model": "model-map"},
        {"phase": "reduce", "base_url": "https://reduce.stub.invalid/v1", "model": "big"},
    ]
    # Reopening shows what was bound, not what the settings say today.
    w.slot("reduce", model="other")
    assert w.job(job)["grant"] == job["grant"]
    w.slot("reduce", model="big")
    body = {"job_id": job["job_id"], "preauth_hash": job["preauth_hash"]}
    w.ok("POST", f"/api/datasets/{w.dataset_id}/ai/run", json=body)
    assert w.job(job)["status"] == "SUCCEEDED"
    sent = {(u.removesuffix("/chat/completions"), c["model"]) for u, c in
            zip(w.llm.urls, w.llm.calls, strict=True)}  # fmt: skip
    assert sent == {(g["base_url"], g["model"]) for g in job["grant"]}
    assert w.preview(mode="mapreduce")["grant"] == []


def test_grant_without_a_stored_list_is_refused(world: World) -> None:
    """A run that cannot show its destinations cannot be authorized, even with a valid hash."""
    w = world
    w.enable()
    job = w.preview(mode="mapreduce", confirm_mode="preauthorized")
    repo = w.client.app.state.container.ai_run_service._runs  # type: ignore[attr-defined]
    repo.save_run(repo.get_run(job["job_id"]).model_copy(update={"grant_endpoints": {}}))
    body = {"job_id": job["job_id"], "preauth_hash": job["preauth_hash"]}
    url = f"/api/datasets/{w.dataset_id}/ai/run"
    assert w.error("POST", url, json=body) == "UNVERIFIED_AI_DISPATCH"
    assert w.llm.calls == []


@pytest.mark.parametrize("change", ["rename", "hide", "words", "off"])
def test_queued_batches_stop_when_anything_behind_them_changes(world: World, change: str) -> None:
    w = world
    w.enable()
    w.slot("map", concurrency=1)
    member = f"/api/groups/{w.group_id}/members/{BOB}"
    act = {
        "rename": lambda: w.ok("PATCH", member, json={"custom_display_name": "剧本杀"}),
        "hide": lambda: w.ok("PATCH", member, json={"hide_in_share": True}),
        "words": lambda: w.ok(
            "POST",
            f"/api/groups/{w.group_id}/lexicon",
            json={"rule_type": "exclude", "source_term": "剧本"},
        ),
        "off": lambda: w.ok("PATCH", "/api/ai/config", json={"enabled": False}),
    }[change]

    def once(_phase: str, _body: dict[str, Any]) -> None:
        if len(w.llm.calls) == 1:
            act()

    w.llm.override = once
    job = w.run(w.preview(mode="mapreduce"))
    assert len(w.llm.calls) == 1 and job["status"] == "FAILED"
    assert [b["status"] for b in job["batches"]].count("succeeded") == 1
    if change != "off":
        for step in ("retry", "continue"):
            url = f"/api/ai/jobs/{job['job_id']}/{step}"
            assert w.error("POST", url) == "UNVERIFIED_AI_DISPATCH"
    assert len(w.llm.calls) == 1


def test_too_small_budget_is_refused_at_preview(world: World) -> None:
    w = world
    w.enable()
    url = f"/api/datasets/{w.dataset_id}/ai/preview"
    body = {"mode": "mapreduce", "max_budget_tokens": 5_000}
    assert w.error("POST", url, json=body) == "AI_BUDGET_EXCEEDED"
    # A task can lower the global cap but never raise it.
    job = w.preview(mode="mapreduce", max_budget_tokens=900_000)
    assert job["max_budget_tokens"] == 40_000


# ---- 3. privacy across the whole path ------------------------------------------------------


def test_outbound_text_and_storage_hold_no_identity(world: World) -> None:
    w = world
    w.enable()
    artifact = w.narrate()
    pair = {"target": "pair", "member_a": ALICE, "member_b": DAVE}
    w.artifact(w.run(w.preview(mode="ondemand", **pair)))
    w.artifact(w.run(w.preview(mode="ondemand", target="compare", preset="halves")))
    w.artifact(w.run(w.preview(mode="microcopy", member_key=ALICE)))
    sent = w.llm.sent_text
    assert "P01" in sent and "接龙" in sent
    for secret in SECRETS:
        assert secret not in sent, f"leaked: {secret}"
    assert "合成叙事群" not in sent and "msg_00" not in sent
    # The forged placeholder in the chat was defused before it could mean anything.
    assert "{{member:" not in sent

    raw = json.dumps(artifact["sections"], ensure_ascii=False)
    assert f"{{{{member:{ALICE}}}}}" in raw or f"{{{{member:{BOB}}}}}" in raw
    stored = [s["text"] + s["title"] for s in artifact["sections"]]
    assert not any("P01" in t or "爱丽丝" in t for t in stored)
    assert section(artifact, "role")["display"]["subject"] in {"爱丽丝", "鲍勃", "卡罗尔", "戴夫"}


def _texts_drawn(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    drawn: list[str] = []
    original = ImageDraw.ImageDraw.text

    def _spy(self: Any, xy: Any, text: Any, *args: Any, **kwargs: Any) -> Any:
        drawn.append(str(text))
        return original(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", _spy)
    return drawn


def _named_narrative(phase: str, body: dict[str, Any]) -> dict[str, Any] | None:
    """Reduce and microcopy answers that name members in every possible place."""
    if phase == "microcopy" and "group.valid_messages" in user_text(body):
        return {"comment": "P01 和 P02 总是先开口。", "closing": "谢谢 P01，也谢谢 P02。"}
    if phase == "microcopy":
        code = user_text(body).split("卡片主题：")[1][:3]
        if not code.startswith("P"):
            return None
        return {
            "comment": f"{code} 留下 {{{{stat:{code}.messages}}}} 条发言。",
            "closing": f"{code}，下次见。",
        }
    if phase != "reduce":
        return None
    answer = default(phase, body)
    facts = answer["facts"]
    ids = facts["stages"][0]["evidence_ids"]
    facts["stages"][0]["text"] = (
        "P01 起了头，P02 接着往下说，P01 一共 {{stat:group.valid_messages}} 条里最早。"
    )
    facts["roles"] = [
        {"title": "开场的人", "member": "P01", "text": "P01 常常起头。", "evidence_ids": ids},
        {"title": "接话的人", "member": "P02", "text": "P02 很快接上。", "evidence_ids": ids},
    ]
    answer["creative"]["theatre"]["lines"] = [
        {"speaker": "P01", "text": "P02，把灯打开吧。"},
        {"speaker": "P02", "text": "钟楼又敲响啦。"},
    ]
    return answer


def test_frozen_report_follows_rename_hide_and_anonymous_mode(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = world
    w.enable()
    w.llm.override = _named_narrative
    narrative = w.approve_all(w.narrate())
    cards = w.approve_all(
        w.artifact(w.run(w.preview(mode="microcopy", modules=["group-overview", "time-rhythm"])))
    )
    personal = w.approve_all(w.artifact(w.run(w.preview(mode="microcopy", member_key=ALICE))))
    plan = w.plan()
    pid = plan["plan_id"]
    for a in (narrative, cards, personal):
        res = w.ok("POST", f"/api/plans/{pid}/ai", json={"artifact_id": a["artifact_id"]})
        assert res["skipped"] == []
    before = res["plan"]["version_pins"]["ai_artifact_version"]
    assert before.startswith("ai-")
    frozen = w.ok("POST", f"/api/datasets/{w.dataset_id}/plans/{pid}/freeze")
    assert frozen["version_pins"]["ai_artifact_version"] == before

    drawn = _texts_drawn(monkeypatch)

    def export() -> tuple[str, dict[str, Any]]:
        """Everything a recipient could read, from all three formats."""
        bundle = w.ok("GET", f"/api/plans/{pid}/preview")["bundle"]
        html = w.client.post(f"/api/plans/{pid}/export/html").text
        raw = w.client.post(f"/api/plans/{pid}/export/zip").content
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            site = "".join(zf.read(n).decode("utf-8", "ignore") for n in zf.namelist())
        drawn.clear()
        for scope in ("group", "personal"):
            png = w.client.post(f"/api/plans/{pid}/export/poster", json={"scope": scope})
            assert Image.open(io.BytesIO(png.content)).format == "PNG"
        return html + site + "\n".join(drawn), bundle

    text, bundle = export()
    assert "爱丽丝 起了头" in text and "爱丽丝，下次见" in text
    assert "谢谢 爱丽丝" in "".join(drawn)
    assert "AI 解读 · 非统计事实" in drawn
    stage = next(s for s in bundle["aiSections"] if s["kind"] == "stage")
    total = bundle["posterSummary"]["validMessages"]
    assert f"一共 {total} 条" in stage["text"]
    assert stage["coverageNote"].startswith("AI 阅读了")
    for secret in (CANARY, "u_alice_ai", "310001", "{{member:", "{{stat:", "msg_00"):
        assert secret not in text, secret

    # Rename: applied everywhere, numbers unchanged.
    url = f"/api/groups/{w.group_id}/members/{ALICE}"
    w.ok("PATCH", url, json={"custom_display_name": "新名字"})
    text, _ = export()
    assert "新名字 起了头" in text and "爱丽丝 起了头" not in text

    # Hide: sections about her disappear, other mentions become an anonymous code.
    w.ok("PATCH", url, json={"hide_in_share": True})
    text, bundle = export()
    for name in ("新名字", "爱丽丝"):
        assert name not in text, name
    kinds = [(s["kind"], s["subject"]) for s in bundle["aiSections"]]
    assert ("role", "鲍勃") in kinds and len([k for k in kinds if k[0] == "role"]) == 1
    stage = next(s for s in bundle["aiSections"] if s["kind"] == "stage")
    assert stage["text"].startswith("成员#01 起了头，鲍勃")
    assert any("待人工复核" in f or "请人工复核" in f for f in bundle["aiReviewFlags"])
    assert all(p["displayName"] != "新名字" for p in bundle["personalBundles"])
    pins = w.ok("GET", f"/api/plans/{pid}")["version_pins"]
    assert pins == frozen["version_pins"]

    # Unhide: the frozen copy comes back complete, because only placeholders were stored.
    w.ok("PATCH", url, json={"hide_in_share": False})
    text, _ = export()
    assert "新名字 起了头" in text


def test_anonymous_mode_covers_ai_copy(world: World) -> None:
    w = world
    w.enable()
    w.llm.override = _named_narrative
    narrative = w.approve_all(w.narrate())
    plan = w.ok(
        "POST",
        f"/api/datasets/{w.dataset_id}/plans",
        json={"privacy_options": {"anonymous_mode": True}},
    )
    pid = plan["plan_id"]
    w.ok("POST", f"/api/plans/{pid}/ai", json={"artifact_id": narrative["artifact_id"]})
    w.ok("POST", f"/api/datasets/{w.dataset_id}/plans/{pid}/freeze")
    html = w.client.post(f"/api/plans/{pid}/export/html").text
    assert "成员#01 起了头" in html
    for name in ("爱丽丝", "鲍勃", "卡罗尔", "戴夫", "伊芙"):
        assert name not in html


def test_api_key_never_leaves_its_local_file(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    w = world
    caplog.set_level("DEBUG")
    w.enable()
    config = w.client.get("/api/ai/config").text
    assert API_KEY not in config and '"has_api_key":true' in config and "••••cdef" in config
    artifact = w.narrate()
    assert w.llm.headers[0]["authorization"] == f"Bearer {API_KEY}"
    assert API_KEY not in w.llm.sent_text and API_KEY not in json.dumps(artifact)

    # An upstream that echoes the key in its error must not get it into ours.
    w.llm.override = lambda _p, _b: httpx.Response(401, text=f"bad key {API_KEY}")
    job = w.run(w.preview(mode="microcopy", modules=["group-overview"]))
    assert job["status"] == "FAILED" and job["batches"][0]["error_code"] == "HTTP_401"
    assert API_KEY not in json.dumps(job)

    # Neither may a rejected settings request.
    bad = w.client.patch(
        "/api/ai/config/slots/map", json={"api_key": API_KEY, "concurrency": 99, "oops": 1}
    )
    assert bad.status_code == 422 and API_KEY not in bad.text

    secret_file = w.data_dir / "secrets" / "ai_keys.json"
    assert secret_file.stat().st_mode & 0o777 == 0o600
    assert secret_file.parent.stat().st_mode & 0o777 == 0o700
    for path in w.data_dir.rglob("*"):
        if path.is_file() and path != secret_file:
            assert API_KEY.encode() not in path.read_bytes(), path
    assert API_KEY not in caplog.text

    # A rejected move keeps both the old address and its key.
    for bad_key in ("bad key", "密钥密钥"):
        body = {"base_url": "https://other.invalid/v1", "api_key": bad_key}
        assert w.error("PATCH", "/api/ai/config/slots/microcopy", json=body) == "AI_CONFIG_INVALID"
        kept = w.ok("GET", "/api/ai/config")["slots"][0]
        assert kept["base_url"] == BASE_URL and kept["has_api_key"]

    # Pointing the slot at another server must not hand it the old key.
    moved = w.slot("microcopy", base_url="https://attacker.invalid/v1")
    assert moved["has_api_key"] is False
    for url in ("http://llm.example.com/v1", "https://u:p@h.com/v1", "ftp://h", "https://h/?k=1"):
        body = {"base_url": url}
        code = w.error("PATCH", "/api/ai/config/slots/microcopy", json=body)
        assert code == "AI_CONFIG_INVALID", url
    assert w.slot("microcopy", base_url="http://127.0.0.1:11434/v1")["configured"]


# ---- 4. verification, review, and resumable batches ----------------------------------------


def _reduce_with(**facts: Any) -> Any:
    def _answer(phase: str, body: dict[str, Any]) -> dict[str, Any] | None:
        if phase != "reduce":
            return None
        answer = default(phase, body)
        ids = answer["facts"]["stages"][0]["evidence_ids"]
        for key, items in facts.items():
            answer["facts"][key] = [
                {"title": "", "evidence_ids": ids, **{k: v for k, v in i.items()}} for i in items
            ]
        return answer

    return _answer


def test_gates_block_numbers_scope_quotes_and_low_samples(world: World) -> None:
    w = world
    w.enable()
    w.llm.override = _reduce_with(
        stages=[
            {"text": "一共有 {{stat:group.valid_messages}} 条发言。"},
            {"text": "一共有 367 条发言。"},
            {"text": "足足三百多条发言。"},
            {"text": "占了百分之四十。"},
            {"text": "统计是 {{stat:group.made_up}}。"},
            {"text": "占位 {{secret:x}}。"},
        ],
        chronicle=[
            {"text": "没有证据。", "evidence_ids": []},
            {"text": "越界证据。", "evidence_ids": ["m0001", "m9999"]},
            {"text": "一条证据。", "evidence_ids": ["m0001"]},
            {"text": "unknown"},
            {"text": "有人说“这句话是我编出来的呀”。"},
            {"text": "P88 也在场。"},
            {"text": "联系 QQ：123456789。"},
        ],
        highlights=[
            {"text": "真话。", "quotes": [{"evidence_id": "m0001", "text": "今晚继续讨论"}]},
            {"text": "改过。", "quotes": [{"evidence_id": "m0001", "text": "今晚不再讨论"}]},
        ],
        memes=[
            {"text": "他们其实互相喜欢上了对方。"},
            {"text": "他是故意不回的。"},
            {"text": "大家都很生气。"},
            {"text": "模型说这是推断。", "inference": ["motive"]},
        ],
        roles=[
            {"member": "P01", "text": "常常起头。"},
            {"member": "P05", "text": "偶尔路过。"},
            {"text": "没有写是谁。"},
        ],
    )
    artifact = w.narrate()
    by_kind: dict[str, list[Any]] = {}
    for s in artifact["sections"]:
        by_kind.setdefault(s["kind"], []).append(s)

    stages = by_kind["stage"]
    total = artifact["stats"]["group.valid_messages"]["text"]
    assert stages[0]["status"] == "passed"
    assert stages[0]["display"]["text"] == f"一共有 {total} 条发言。"
    assert "{{stat:group.valid_messages}}" in stages[0]["text"]
    assert [codes(s) & {"UNBOUND_NUMBER"} for s in stages[1:4]] == [{"UNBOUND_NUMBER"}] * 3
    assert "UNKNOWN_STAT" in codes(stages[4]) and "ILLEGAL_PLACEHOLDER" in codes(stages[5])

    events = by_kind["chronicle"]
    assert "NO_EVIDENCE" in codes(events[0])
    assert "EVIDENCE_OUT_OF_SCOPE" in codes(events[1]) and events[1]["status"] == "blocked"
    assert events[2]["status"] == "passed" and events[2]["requires_human_review"]
    assert events[3]["status"] == "unknown" and not events[3]["publishable"]
    assert "UNVERIFIED_INLINE_QUOTE" in codes(events[4])
    assert "UNKNOWN_MEMBER_CODE" in codes(events[5])
    assert "PRIVACY_LEAK" in codes(events[6])

    real, faked = by_kind["highlight"]
    assert real["status"] == "passed" and faked["status"] == "blocked"
    assert "QUOTE_MISMATCH" in codes(faked)

    for s, code in zip(
        by_kind["meme"],
        ("REVIEW_RELATION", "REVIEW_MOTIVE", "REVIEW_EMOTION", "REVIEW_DECLARED"),
        strict=True,
    ):
        assert s["requires_human_review"] and code in codes(s) and not s["publishable"]

    good, quiet, nobody = by_kind["role"]
    assert good["status"] == "passed" and good["requires_human_review"]
    assert "INSUFFICIENT_SPEECH" in codes(quiet) and "NO_SUBJECT" in codes(nobody)
    url = f"/api/ai/artifacts/{artifact['artifact_id']}/review"
    body = {"section_id": quiet["section_id"], "decision": "approved"}
    assert w.error("POST", url, json=body) == "AI_CONTENT_NOT_PUBLISHABLE"

    # The personal card of a quiet member is refused before anything is sent.
    sent = len(w.llm.calls)
    preview = f"/api/datasets/{w.dataset_id}/ai/preview"
    body = {"mode": "microcopy", "member_key": EVE}
    assert w.error("POST", preview, json=body) == "AI_INSUFFICIENT_SAMPLE"
    assert len(w.llm.calls) == sent


def test_unreviewed_copy_cannot_reach_a_report(world: World) -> None:
    w = world
    w.enable()
    artifact = w.narrate()
    role = section(artifact, "role")
    pid = w.plan()["plan_id"]
    url = f"/api/plans/{pid}/ai"
    body = {"artifact_id": artifact["artifact_id"]}
    assert (
        w.error("POST", url, json={**body, "section_ids": [role["section_id"]]})
        == "AI_CONTENT_NOT_PUBLISHABLE"
    )
    res = w.ok("POST", url, json=body)
    assert role["section_id"] in {s["section_id"] for s in res["skipped"]}
    bundle = w.ok("GET", f"/api/plans/{pid}/preview")["bundle"]
    assert "role" not in {s["kind"] for s in bundle["aiSections"]}

    approved = w.review(artifact, role, "approved")
    w.ok("POST", url, json={**body, "section_ids": [role["section_id"]]})
    bundle = w.ok("GET", f"/api/plans/{pid}/preview")["bundle"]
    assert "role" in {s["kind"] for s in bundle["aiSections"]}
    # Rejecting it later takes it out of the draft again.
    w.review(approved, role, "rejected")
    bundle = w.ok("GET", f"/api/plans/{pid}/preview")["bundle"]
    assert "role" not in {s["kind"] for s in bundle["aiSections"]}


def test_manual_edits_are_verified_again(world: World) -> None:
    w = world
    w.enable()
    artifact = w.narrate()
    role = section(artifact, "role")
    artifact = w.review(artifact, role, "approved")
    cases = {
        "ILLEGAL_PLACEHOLDER": {"text": "看 {{member:uid:nobody}}。"},
        "UNKNOWN_STAT": {"text": "共 {{stat:x.y}} 条。"},
        "EVIDENCE_OUT_OF_SCOPE": {"text": "改写。", "evidence_ids": ["msg_9999"]},
        "PRIVACY_LEAK": {"text": "手机 13800138000。"},
        "UNBOUND_NUMBER": {"text": "整整 42 次。"},
    }
    for code, change in cases.items():
        edited = section(w.edit(artifact, role, **change), "role")
        assert edited["status"] == "blocked" and code in codes(edited), code
        artifact = w.ok("GET", f"/api/datasets/{w.dataset_id}/ai/artifacts")[0]

    # A name typed by hand becomes a placeholder, and the old approval is gone.
    artifact = w.edit(artifact, role, text="爱丽丝常常起头。", evidence_ids=role["evidence_ids"])
    fixed = section(artifact, "role")
    assert fixed["text"] == f"{{{{member:{ALICE}}}}}常常起头。"
    assert fixed["status"] == "passed" and fixed["review"] == "pending"
    assert fixed["edited"] and not fixed["publishable"]

    detail = w.ok("GET", f"/api/ai/artifacts/{artifact['artifact_id']}")
    assert [v["version"] for v in detail["versions"]] == list(range(len(cases) + 2, 0, -1))
    first = w.ok("GET", f"/api/ai/artifacts/{detail['versions'][-1]['artifact_id']}")["artifact"]
    assert section(first, "role")["text"] == role["text"] and not first["is_latest"]
    body = {"sections": [{"section_id": role["section_id"], "text": "改旧版"}]}
    url = f"/api/ai/artifacts/{first['artifact_id']}/verify"
    assert w.error("POST", url, json=body) == "AI_CONTENT_NOT_PUBLISHABLE"


def test_failed_batches_resume_and_finished_ones_are_kept(world: World) -> None:
    w = world
    w.enable()
    job = w.preview(mode="mapreduce")
    maps = len(job["batches"])
    seen: list[str] = []

    def flaky(phase: str, body: dict[str, Any]) -> Any:
        period = user_text(body).split("\n", 1)[0]
        seen.append(period)
        if phase == "map" and len(seen) == 2:
            return httpx.Response(503, text="busy")
        return None

    w.llm.override = flaky
    w.slot("map", concurrency=1)
    job = w.run(job)
    assert job["status"] == "FAILED"
    states = [b["status"] for b in job["batches"]]
    assert states.count("failed") == 1 and states.count("succeeded") == maps - 1
    failed = next(b for b in job["batches"] if b["status"] == "failed")
    assert failed["error_code"] == "HTTP_503"

    # The generic job endpoint retries AI jobs too, and only what failed.
    w.ok("POST", f"/api/jobs/{job['job_id']}/retry")
    job = w.job(job)
    assert len(seen) == maps + 1 and seen[-1] == seen[1]
    assert job["awaiting_phase"] == "reduce"
    kept = {b["batch_id"]: b["attempts"] for b in job["batches"] if b["phase"] == "map"}
    assert sorted(kept.values()) == [1] * (maps - 1) + [2]
    assert w.artifact(w.run(job))["coverage"]["coverage_ratio"] > 0


def test_partial_continue_reports_the_smaller_coverage(world: World) -> None:
    w = world
    w.enable()
    job = w.preview(mode="mapreduce")
    full = job["coverage"]["read_messages"]
    first = job["batches"][0]["label"]
    w.llm.override = lambda phase, body: (
        "not json" if phase == "map" and f"时段：{first}\n" in user_text(body) else None
    )
    job = w.run(job)
    assert job["status"] == "FAILED"
    assert job["batches"][0]["error_code"] == "INVALID_MODEL_OUTPUT"
    w.ok("POST", f"/api/ai/jobs/{job['job_id']}/continue")
    artifact = w.artifact(w.run(w.job(job)))
    lost = job["batches"][0]["coverage"]["read_messages"]
    assert artifact["coverage"]["read_messages"] == full - lost
    assert artifact["coverage"]["missing_batches"] == 1


def test_only_messages_that_were_sent_can_be_evidence(world: World) -> None:
    """Unconfirmed batches never left the machine: not as evidence, quote, edit, or rewrite."""
    w = world
    w.enable()
    job = w.preview(mode="mapreduce")
    late = {**job, "batches": job["batches"][-1:]}
    assert w.run(late)["awaiting_phase"] == "map"
    sent = [line[0] for line in chat_lines(w.llm.calls[0])]
    assert "m0001" not in sent
    w.ok("POST", f"/api/ai/jobs/{job['job_id']}/continue")
    job_now = w.job(job)
    assert job_now["awaiting_phase"] == "reduce"

    # The leftover map batches are closed: confirming one now would send it for nothing.
    old = {"job_id": job["job_id"], "confirmations": [
        {k: job["batches"][0][k] for k in ("batch_id", "preview_hash")}
    ]}  # fmt: skip
    url = f"/api/datasets/{w.dataset_id}/ai/run"
    assert w.error("POST", url, json=old) == "NOT_FOUND"

    def cite(_phase: str, _body: dict[str, Any]) -> dict[str, Any]:
        quote = [{"evidence_id": "m0002", "text": "这个设定真的很有意思"}]
        rows = [
            {"title": "有效", "text": "聊了剧本。", "evidence_ids": sent[:2]},
            {"title": "越界", "text": "聊了剧本。", "evidence_ids": ["m0001", "m0002"]},
            {"title": "引语越界", "text": "聊。", "evidence_ids": sent[:2], "quotes": quote},
        ]
        return {"facts": {"chronicle": rows}}

    w.llm.override = cite
    reduce_only = [b for b in job_now["batches"] if b["phase"] == "reduce"]
    artifact = w.artifact(w.run({**job_now, "batches": reduce_only}))
    good, outside, quoted = artifact["sections"]
    assert good["publishable"]
    for s in (outside, quoted):
        assert s["status"] == "blocked" and "EVIDENCE_OUT_OF_SCOPE" in codes(s)
    assert artifact["coverage"]["read_messages"] == len(sent)

    # A real message of the dataset that was not sent stays out of reach for edits.
    edited = w.edit(artifact, good, evidence_ids=["msg_0001", *good["evidence_ids"]])
    assert "EVIDENCE_OUT_OF_SCOPE" in codes(edited["sections"][0])


def test_windowed_copy_keeps_its_own_numbers_and_scope(world: World) -> None:
    w = world
    w.enable()
    day = {"start_ts_ms": 1_767_196_800_000, "end_ts_ms": 1_767_196_800_000 + 10 * 86_400_000 - 1}
    full = w.narrate()
    windowed = w.narrate(**day)
    total = windowed["coverage"]["total_messages"]
    assert total < full["coverage"]["total_messages"] == 367
    assert windowed["stats"]["group.valid_messages"]["text"] == str(total)
    assert not windowed["in_scope"] and full["in_scope"]
    cards = w.artifact(w.run(w.preview(mode="microcopy", modules=["group-overview"], **day)))
    assert cards["stats"]["group.valid_messages"]["text"] == str(total)
    pid = w.plan()["plan_id"]
    url = f"/api/plans/{pid}/ai"
    for a in (windowed, cards):
        body = {"artifact_id": a["artifact_id"]}
        assert w.error("POST", url, json=body) == "AI_CONTENT_NOT_PUBLISHABLE"
    w.ok("POST", url, json={"artifact_id": full["artifact_id"]})
    # A window outside the dataset adds nothing: the same messages, the same scope check.
    preview = f"/api/datasets/{w.dataset_id}/ai/preview"
    body = {"mode": "microcopy", "member_key": ALICE, "end_ts_ms": day["end_ts_ms"]}
    assert w.error("POST", preview, json=body) == "AI_INSUFFICIENT_SAMPLE"


def test_copy_of_another_interaction_scope_stays_out_of_the_report(world: World) -> None:
    w = world
    w.enable()
    everyone = w.narrate()
    humans = w.narrate(interaction_scope="human_only")
    pid = w.plan()["plan_id"]
    url = f"/api/plans/{pid}/ai"
    body = {"artifact_id": humans["artifact_id"]}
    assert w.error("POST", url, json=body) == "AI_CONTENT_NOT_PUBLISHABLE"
    plan = w.ok("POST", url, json={"artifact_id": everyone["artifact_id"]})["plan"]
    privacy = {**plan["privacy_options"], "interaction_scope": "human_only"}
    plan = w.ok(
        "PUT", f"/api/datasets/{w.dataset_id}/plans/{pid}", json={"privacy_options": privacy}
    )
    assert plan["ai_content"]["sections"] == []
    w.ok("POST", url, json=body)


def test_empty_answers_can_be_retried_without_repeating_the_rest(world: World) -> None:
    w = world
    w.enable()
    job = w.run(w.preview(mode="mapreduce"))
    maps = len(w.llm.calls)
    w.llm.override = lambda _p, _b: {"facts": {}}
    job = w.run(job)
    reduce = next(b for b in job["batches"] if b["phase"] == "reduce")
    assert job["status"] == "FAILED" and reduce["error_code"] == "INVALID_MODEL_OUTPUT"
    w.llm.override = None
    w.ok("POST", f"/api/ai/jobs/{job['job_id']}/retry")
    assert w.artifact(w.job(job))["sections"]
    assert [phase_of(c) for c in w.llm.calls[maps:]] == ["reduce", "reduce"]

    w.llm.override = lambda _p, _b: {"images": []}
    base = f"/api/groups/{w.group_id}/vlm"
    vlm = w.ok("POST", f"{base}/preview", json={"dataset_id": w.dataset_id, "md5s": [MD5["a"]]})
    w.ok("POST", f"{base}/run", json=w.confirm_body(vlm))
    assert w.job(vlm)["batches"][0]["error_code"] == "INVALID_MODEL_OUTPUT"


def test_map_answers_cannot_carry_text_into_reduce_through_any_field(world: World) -> None:
    w = world
    w.enable()
    marker = "爱丽丝 https://pan.example.com/私密/路径?token=tok_secret 13800138000"

    def smuggle(phase: str, body: dict[str, Any]) -> dict[str, Any] | None:
        if phase != "map":
            return None
        ids = [r[0] for r in chat_lines(body)[:2]]
        good = {"evidence_ids": [*ids, marker, f"[{ids[0]}]"]}
        return {
            "events": [
                {"title": marker, "summary": marker, **good,
                 "quotes": [{"evidence_id": marker, "text": "x"},
                            {"evidence_id": ids[0], "text": marker}]},
                {"title": "没有有效证据", "summary": "丢弃", "evidence_ids": ["m9999", marker]},
            ],
            "memes": [{"term": marker, "note": marker, "trend": marker, **good}],
            "member_notes": [{"member": marker, "note": "丢弃", **good},
                             {"member": "P01", "note": marker, **good}],
            "atmosphere": {"text": marker, "inference": [marker], "member": marker, **good},
        }  # fmt: skip

    w.llm.override = smuggle
    job = w.run(w.preview(mode="mapreduce"))
    w.run(job)
    sent = user_text(w.llm.calls[-1])
    assert phase_of(w.llm.calls[-1]) == "reduce" and "[链接 pan.example.com]" in sent
    assert "丢弃" not in sent and "m9999" not in sent
    for secret in (*SECRETS, "私密", "路径"):
        assert secret not in sent, secret


def test_interrupted_run_can_be_resumed_after_restart(world: World) -> None:
    w = world
    w.enable()
    job = w.preview(mode="microcopy", modules=["group-overview"])
    container = w.client.app.state.container  # type: ignore[attr-defined]
    from app.services.ai_run_models import BatchConfirmation

    b = job["batches"][0]
    container.ai_run_service.confirm(
        job["job_id"], [BatchConfirmation(b["batch_id"], b["preview_hash"])]
    )  # claimed, then the process dies before sending
    app = create_app(AppConfig(data_dir=w.data_dir), ai_transport=w.llm.transport)
    with TestClient(app) as client:
        state = client.get(f"/api/ai/jobs/{job['job_id']}").json()
        assert state["status"] == "FAILED" and state["batches"][0]["status"] == "failed"
        client.post(f"/api/ai/jobs/{job['job_id']}/retry")
        assert client.get(f"/api/ai/jobs/{job['job_id']}").json()["status"] == "SUCCEEDED"


def test_cancelled_job_sends_nothing_more(world: World) -> None:
    w = world
    w.enable()
    job = w.preview(mode="mapreduce")
    w.ok("POST", f"/api/jobs/{job['job_id']}/cancel")
    url = f"/api/datasets/{w.dataset_id}/ai/run"
    assert w.error("POST", url, json=w.confirm_body(job)) == "DOMAIN_ERROR"
    assert w.llm.calls == []


def test_single_section_rewrite_keeps_the_rest(world: World) -> None:
    w = world
    w.enable()
    artifact = w.approve_all(w.narrate())
    for kind in ("stage", "theatre"):
        target = section(artifact, kind)
        job = w.ok(
            "POST",
            f"/api/ai/artifacts/{artifact['artifact_id']}/regenerate",
            json={"section_id": target["section_id"]},
        )
        before = len(w.llm.calls)
        assert job["awaiting_phase"]
        fresh = w.artifact(w.run(job))
        assert len(w.llm.calls) == before + 1
        assert fresh["version"] == artifact["version"] + 1
        new = section(fresh, kind)
        assert new["section_id"] == target["section_id"]
        assert (new["text"], new["lines"]) != (target["text"], target["lines"])
        others = [s for s in fresh["sections"] if s["section_id"] != target["section_id"]]
        assert others == [
            s for s in artifact["sections"] if s["section_id"] != target["section_id"]
        ]
        artifact = fresh


def test_creative_is_optional_separate_and_never_real(world: World) -> None:
    w = world
    w.enable()
    # Not requested: neither asked for nor accepted, even if the model volunteers it.
    job = w.run(w.run(w.preview(mode="mapreduce")))
    plain = w.artifact(job)
    assert {"award", "theatre"}.isdisjoint({s["kind"] for s in plain["sections"]})
    assert "小剧场" not in w.llm.calls[-1]["messages"][0]["content"]

    def copied(phase: str, body: dict[str, Any]) -> dict[str, Any] | None:
        if phase != "reduce":
            return None
        answer = default(phase, body)
        answer["creative"]["theatre"]["lines"] = [
            {"speaker": "P01", "text": "今晚继续讨论星灯社的剧本吗"}
        ]
        return answer

    w.llm.override = copied
    fake = section(w.narrate(theatre_world="海边灯塔"), "theatre")
    assert "REAL_QUOTE_IN_FICTION" in codes(fake)
    assert "海边灯塔" in w.llm.calls[-1]["messages"][0]["content"]

    w.llm.override = None
    artifact = w.approve_all(w.narrate())
    tiers = {s["kind"]: s["evidence_tier"] for s in artifact["sections"]}
    assert tiers["theatre"] == tiers["award"] == "ai_creative"
    assert {v for k, v in tiers.items() if k not in {"theatre", "award"}} == {"ai_interpretation"}
    pid = w.plan()["plan_id"]
    w.ok("POST", f"/api/plans/{pid}/ai", json={"artifact_id": artifact["artifact_id"]})
    versions = set()
    for switches, gone in (
        ({}, set()),
        ({"show_theatre": False}, {"theatre"}),
        ({"show_awards": False}, {"theatre", "award"}),
    ):
        plan = w.ok("PATCH", f"/api/plans/{pid}/ai", json=switches)
        versions.add(plan["version_pins"]["ai_artifact_version"])
        html = w.client.post(f"/api/plans/{pid}/export/html").text
        kinds = {
            s["kind"] for s in w.ok("GET", f"/api/plans/{pid}/preview")["bundle"]["aiSections"]
        }
        assert kinds.isdisjoint(gone) and "stage" in kinds
        assert ("窗外的钟楼又敲响啦" in html) == ("theatre" not in gone)
    assert len(versions) == 3
    w.ok("POST", f"/api/datasets/{w.dataset_id}/plans/{pid}/freeze")
    url = f"/api/plans/{pid}/ai"
    assert w.error("PATCH", url, json={"show_awards": True}) == "FROZEN_PLAN_IMMUTABLE"


def test_pair_reading_always_needs_approval(world: World) -> None:
    """First draft, edit, and rewrite: none of them may drop the review (the text is harmless)."""
    w = world
    w.enable()

    def plain(phase: str, body: dict[str, Any]) -> dict[str, Any]:
        ids = [r[0] for r in chat_lines(body)[:2]]
        return {"sections": [{"title": "常聊剧本", "text": "话题围着剧本。", "evidence_ids": ids}]}

    w.llm.override = plain
    artifact = w.artifact(
        w.run(w.preview(mode="ondemand", target="pair", member_a=ALICE, member_b=DAVE))
    )

    def gated(a: Any) -> Any:
        s = a["sections"][0]
        assert s["requires_human_review"] and s["review"] == "pending" and not s["publishable"]
        return s

    gated(artifact)
    artifact = w.approve_all(artifact)
    assert artifact["sections"][0]["publishable"]
    artifact = w.edit(artifact, gated_id := artifact["sections"][0], text="换个说法。")
    gated(artifact)
    for _ in range(2):
        artifact = w.approve_all(artifact)
        job = w.ok(
            "POST",
            f"/api/ai/artifacts/{artifact['artifact_id']}/regenerate",
            json={"section_id": gated_id["section_id"]},
        )
        artifact = w.artifact(w.run(job))
        gated(artifact)


def test_rewrite_request_cleans_text_the_user_typed(world: World) -> None:
    w = world
    w.enable()
    artifact = w.narrate()
    stage = section(artifact, "stage")
    link = "https://pan.example.com/private/path?token=tok_secret"
    artifact = w.edit(artifact, stage, title=f"看 {link}", text=f"爱丽丝发了 {link} 给大家。")
    job = w.ok(
        "POST",
        f"/api/ai/artifacts/{artifact['artifact_id']}/regenerate",
        json={"section_id": stage["section_id"]},
    )
    w.run(job)
    assert "[链接 pan.example.com]" in w.llm.sent_text
    for secret in SECRETS:
        assert secret not in w.llm.sent_text, secret


def test_fiction_is_compared_with_every_real_message(world: World) -> None:
    """Speech no model ever saw still counts, wherever and however it is copied."""
    w = world
    w.enable()
    job = w.preview(mode="mapreduce", theatre=True)
    first = {**job, "batches": job["batches"][:1]}
    w.run(first)
    w.ok("POST", f"/api/ai/jobs/{job['job_id']}/continue")
    now = w.job(job)
    reduce_only = [b for b in now["batches"] if b["phase"] == "reduce"]
    artifact = w.artifact(w.run({**now, "batches": reduce_only}))
    unsent = "接龙第23棒，剧本杀开场了"
    later = "全角的也行"  # only in a masked message; too short to match on its own
    assert artifact["coverage"]["read_messages"] < artifact["coverage"]["total_messages"]
    scene = section(artifact, "theatre")
    assert scene["publishable"]

    def lines(*texts: str) -> dict[str, Any]:
        return {"lines": [{"speaker": "旁白", "text": t} for t in texts]}

    for change in (
        lines(unsent),
        lines("接龙第23棒", "剧本杀开场了"),
        lines("接，龙。第 23 棒！剧本杀…开场了"),
        {"text": f"旁白念道：{unsent}"},
        {"title": unsent},
    ):
        artifact = w.edit(artifact, scene, **change)
        now_scene = section(artifact, "theatre")
        assert "REAL_QUOTE_IN_FICTION" in codes(now_scene) and not now_scene["publishable"], change
        artifact = w.edit(
            artifact,
            scene,
            title=scene["title"],
            text=scene["text"],
            **lines("窗外的钟楼又敲响啦。"),
        )
        assert section(artifact, "theatre")["publishable"]
    assert section(w.edit(artifact, scene, **lines(later)), "theatre")["publishable"]


def test_fiction_counts_across_member_names_but_excludes_them(world: World) -> None:
    w = world
    w.enable()
    artifact = w.narrate()
    scene = section(artifact, "theatre")
    # The original chat contains “今晚继续讨论星灯社的剧本吗”.
    for text, allowed in (("今晚爱丽丝继续讨论星", True), ("今晚爱丽丝继续讨论星灯", False)):
        artifact = w.edit(artifact, scene, lines=[{"speaker": "旁白", "text": text}])
        scene = section(artifact, "theatre")
        assert scene["publishable"] is allowed
        assert ("REAL_QUOTE_IN_FICTION" in codes(scene)) is not allowed


def _age(w: World, artifact_id: str, version: str) -> None:
    """Rewrite a stored draft as if an older release had saved it."""
    container = w.client.app.state.container  # type: ignore[attr-defined]
    repo = container.ai_artifact_service._repo
    repo.save(repo.get(artifact_id).model_copy(update={"task_version": version}))


@pytest.mark.parametrize("version", ["5.0.0", "5.0.1", "weird", ""])
def test_drafts_without_reliable_evidence_must_be_regenerated(world: World, version: str) -> None:
    w = world
    w.enable()
    artifact = w.narrate()
    aid = artifact["artifact_id"]
    _age(w, aid, version)
    shown = w.ok("GET", f"/api/ai/artifacts/{aid}")["artifact"]
    assert shown["needs_regeneration"] and not any(s["publishable"] for s in shown["sections"])
    stage, role = section(shown, "stage"), section(shown, "role")
    sent = len(w.llm.calls)
    review = {"section_id": role["section_id"], "decision": "approved"}
    for url, body in (
        (f"/api/ai/artifacts/{aid}/review", review),
        (f"/api/ai/artifacts/{aid}/regenerate", {"section_id": stage["section_id"]}),
        (f"/api/plans/{w.plan()['plan_id']}/ai", {"artifact_id": aid}),
    ):
        assert w.error("POST", url, json=body) == "AI_CONTENT_NOT_PUBLISHABLE"
    change = {"sections": [{"section_id": stage["section_id"], "text": "换个说法。"}]}
    url = f"/api/ai/artifacts/{aid}/verify"
    assert w.error("POST", url, json=change) == "AI_CONTENT_NOT_PUBLISHABLE"
    checked = w.ok("POST", url, json={"sections": []})["artifact"]  # re-checking stays possible
    assert checked["version"] == shown["version"]
    assert all("LEGACY_VERSION" in codes(s) for s in checked["sections"])
    assert len(w.llm.calls) == sent


def test_copy_is_checked_again_by_current_rules_when_attached(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stored "passed" is not enough: rules and data may have changed since."""
    w = world
    w.enable()
    artifact = w.narrate()
    aid = artifact["artifact_id"]
    _age(w, aid, "5.0.2")
    repo = w.client.app.state.container.ai_artifact_service._repo  # type: ignore[attr-defined]
    stored = repo.get(aid)
    bad = tuple(
        s.model_copy(update={"text": "一共 999 条。"}) if s.kind == "stage" else s
        for s in stored.sections
    )
    repo.save(stored.model_copy(update={"sections": bad}))
    pid = w.plan()["plan_id"]
    res = w.ok("POST", f"/api/plans/{pid}/ai", json={"artifact_id": aid})
    skipped = {s["section_id"] for s in res["skipped"]}
    assert section(artifact, "stage")["section_id"] in skipped
    current = w.ok("GET", f"/api/ai/artifacts/{aid}")["artifact"]
    assert section(current, "stage")["status"] == "blocked"

    # After the next tightening of the rules, a draft waits until its copy is attached again.
    frozen_pid = w.plan()["plan_id"]
    w.ok("POST", f"/api/plans/{frozen_pid}/ai", json={"artifact_id": aid})
    base = f"/api/datasets/{w.dataset_id}/plans"
    w.ok("POST", f"{base}/{frozen_pid}/freeze")
    kept = w.ok("GET", f"/api/plans/{frozen_pid}/preview")["bundle"]["aiSections"]
    for module in ("recap.ai_sections", "services.studio_service", "services.studio_ai_service"):
        monkeypatch.setattr(f"app.{module}.AI_TASK_VERSION", "9.0.0")
    bundle = w.ok("GET", f"/api/plans/{pid}/preview")["bundle"]
    assert bundle["aiSections"] == [] and any("旧规则" in f for f in bundle["aiReviewFlags"])
    assert w.error("POST", f"{base}/{pid}/freeze") == "AI_CONTENT_NOT_PUBLISHABLE"
    assert w.ok("GET", f"/api/plans/{frozen_pid}/preview")["bundle"]["aiSections"] == kept
    w.ok("POST", f"/api/plans/{pid}/ai", json={"artifact_id": aid})
    w.ok("POST", f"{base}/{pid}/freeze")


@pytest.mark.parametrize("text", ["爱\u200b丽丝", "a.b@example.org", "１３８００１３８０００"])
def test_a_request_that_skipped_cleaning_is_refused(
    world: World, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """The last gate holds even when a path forgets the common cleaning."""
    from app.ai.pseudonymizer import Pseudonymizer

    w = world
    w.enable()
    original = Pseudonymizer.outbound
    monkeypatch.setattr(Pseudonymizer, "outbound", lambda self, t: original(self, t) + text)
    body = {"mode": "mapreduce"}
    code = w.error("POST", f"/api/datasets/{w.dataset_id}/ai/preview", json=body)
    assert code == "AI_CONTENT_NOT_PUBLISHABLE" and not w.llm.calls


def test_edited_copy_is_stored_without_invisible_characters(world: World) -> None:
    w = world
    w.enable()
    artifact = w.narrate()
    stage = section(artifact, "stage")
    artifact = w.edit(artifact, stage, text="爱\u200d丽丝\u200e又来了。")
    shown = json.dumps(section(artifact, "stage"), ensure_ascii=False)
    assert "\u200d" not in shown and "\u200e" not in shown
    repo = w.client.app.state.container.ai_artifact_service._repo  # type: ignore[attr-defined]
    stored = repo.get(artifact["artifact_id"])
    text = next(s.text for s in stored.sections if s.kind == "stage")
    assert text.startswith("{{member:") and text.endswith("}}又来了。")


def test_ondemand_event_reads_complete_context(world: World) -> None:
    w = world
    w.enable()
    events = w.ok("GET", f"/api/datasets/{w.dataset_id}/events")["events"]
    job = w.preview(mode="ondemand", target="event", event_id=events[0]["event_id"])
    assert 50 <= job["coverage"]["read_messages"] <= 300
    artifact = w.artifact(w.run(job))
    assert artifact["sections"][0]["quotes"][0]["text"] == chat_lines(w.llm.calls[-1])[0][2]
    pid = w.plan()["plan_id"]
    body = {"artifact_id": artifact["artifact_id"]}
    assert w.error("POST", f"/api/plans/{pid}/ai", json=body) == "AI_CONTENT_NOT_PUBLISHABLE"


# ---- 5. image captions stay isolated -------------------------------------------------------


def _all_metrics(w: World) -> Any:
    body = w.ok("GET", f"/api/datasets/{w.dataset_id}/metrics/all")
    return {
        mid: {k: m[k] for k in ("availability", "data", "denominators")}
        for mid, m in body["metrics"].items()
    }


def test_captions_are_deduplicated_confirmed_apart_and_never_touch_statistics(
    world: World,
) -> None:
    w = world
    w.enable()
    base = f"/api/groups/{w.group_id}/vlm"
    before = _all_metrics(w)
    candidates = w.ok("GET", f"{base}/candidates", params={"dataset_id": w.dataset_id})
    assert {c["md5"] for c in candidates} == set(MD5.values())
    assert all(c["has_local"] and c["caption"] is None for c in candidates)

    wanted = [MD5["a"], MD5["a"].upper(), MD5["b"], MD5["a"]]
    body = {"dataset_id": w.dataset_id, "md5s": wanted}
    job = w.ok("POST", f"{base}/preview", json=body)
    assert job["coverage"] == {
        "requested": 4, "unique": 2, "cached": 0, "unavailable": 0, "to_send": 2,
    }  # fmt: skip
    batch = job["batches"][0]
    assert batch["image_hash"] and batch["image_hash"] != batch["preview_hash"]
    detail = w.ok("GET", f"/api/ai/jobs/{job['job_id']}/batches/{batch['batch_id']}")
    shown = [i["data_uri"] for i in detail["images"]]
    assert len(shown) == 2

    # Either confirmation alone is not enough.
    for text_hash, image_hash in (
        (batch["preview_hash"], None),
        ("0" * 64, batch["image_hash"]),
        (batch["preview_hash"], batch["preview_hash"]),
    ):
        one = {
            "batch_id": batch["batch_id"], "preview_hash": text_hash, "image_hash": image_hash,
        }  # fmt: skip
        req = {"job_id": job["job_id"], "confirmations": [one]}
        assert w.error("POST", f"{base}/run", json=req) == "UNVERIFIED_AI_DISPATCH"
    assert w.llm.calls == []

    w.ok("POST", f"{base}/run", json=w.confirm_body(job))
    assert w.job(job)["status"] == "SUCCEEDED"
    parts = w.llm.calls[0]["messages"][1]["content"]
    sent = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
    assert sent == shown and all(u.startswith("data:image/jpeg;base64,") for u in sent)
    captions = w.ok("GET", f"{base}/captions")
    assert len(captions["captions"]) == 2 and captions["cache_version"] == 1

    # Cached images are not sent again, and no statistic moved.
    assert w.error("POST", f"{base}/preview", json=body) == "AI_INSUFFICIENT_SAMPLE"
    assert _all_metrics(w) == before
    # Captions reach narrative requests only when asked for.
    job = w.preview(mode="mapreduce", use_captions=True)
    w.run(job)
    assert "[表情包：纯色方块图样0]" in w.llm.sent_text
    assert _all_metrics(w) == before

    # Clearing invalidates pending previews that used captions, and leaves nothing behind.
    pending = w.preview(mode="mapreduce", use_captions=True)
    assert w.ok("DELETE", f"{base}/cache") == {"removed": 2}
    url = f"/api/datasets/{w.dataset_id}/ai/run"
    assert w.error("POST", url, json=w.confirm_body(pending)) == "UNVERIFIED_AI_DISPATCH"
    with sqlite3.connect(w.data_dir / "qq_chat_report.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM vlm_captions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM ai_runs WHERE mode = 'vlm'").fetchone()[0] == 0
    assert _all_metrics(w) == before


def test_captions_are_cleaned_when_stored_and_again_when_used(world: World) -> None:
    w = world
    w.enable()
    base = f"/api/groups/{w.group_id}/vlm"
    told = "爱丽丝发了 https://leak.example/a?token=abc 说 P01 很棒 {{member:uid:x}} 小蓝也在"
    w.llm.override = lambda phase, _b: (
        {"images": [{"image": "I1", "caption": told, "tag": "爱丽丝"}]} if phase == "vlm" else None
    )
    job = w.ok("POST", f"{base}/preview", json={"dataset_id": w.dataset_id, "md5s": [MD5["a"]]})
    w.ok("POST", f"{base}/run", json=w.confirm_body(job))
    row = w.ok("GET", f"{base}/captions")["captions"][0]
    assert row["caption"].startswith("某成员发了 [链接 leak.example] 说 P-01 很棒 〔member")
    assert row["meme_tag"] == "某成员" and "小蓝" in row["caption"]

    # Someone takes that name afterwards: the cached caption must not carry it out.
    url = f"/api/groups/{w.group_id}/members/{BOB}"
    w.ok("PATCH", url, json={"custom_display_name": "小蓝"})
    w.run(w.preview(mode="mapreduce", use_captions=True))
    assert "很棒" in w.llm.sent_text and "P02也在" in w.llm.sent_text
    for leak in ("小蓝", "爱丽丝", "token=abc", "{{member:uid:x}}"):
        assert leak not in w.llm.sent_text, leak


def test_changed_image_file_is_not_sent(world: World) -> None:
    w = world
    w.enable()
    base = f"/api/groups/{w.group_id}/vlm"
    body = {"dataset_id": w.dataset_id, "md5s": [MD5["a"]]}
    job = w.ok("POST", f"{base}/preview", json=body)
    path = w.root / "export" / "resources" / "images" / f"{MD5['a']}.png"
    Image.new("RGB", (64, 64), "black").save(path)
    w.ok("POST", f"{base}/run", json=w.confirm_body(job))
    done = w.job(job)
    assert done["status"] == "FAILED" and w.llm.calls == []
    assert done["batches"][0]["error_code"] == "UNVERIFIED_AI_DISPATCH"
    foreign = {"dataset_id": w.dataset_id, "md5s": ["f" * 32]}
    assert w.error("POST", f"{base}/preview", json=foreign) == "NOT_FOUND"


def _group_rows(db: Path) -> dict[str, int]:
    with sqlite3.connect(db) as conn:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                " AND name NOT LIKE 'messages_fts%'"
            )
        ]
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
        for fts in ("messages_fts_tokens", "messages_fts_trigram"):
            counts[fts] = conn.execute(
                f"SELECT COUNT(*) FROM {fts} WHERE {fts} MATCH '剧本 OR 剧本杀'"
            ).fetchone()[0]
    return {t: n for t, n in counts.items() if n}


def test_deleting_import_or_group_removes_all_ai_data(world: World) -> None:
    w = world
    w.enable()
    base = f"/api/groups/{w.group_id}/vlm"
    vlm = w.ok(
        "POST", f"{base}/preview", json={"dataset_id": w.dataset_id, "md5s": list(MD5.values())}
    )
    w.ok("POST", f"{base}/run", json=w.confirm_body(vlm))
    artifact = w.approve_all(w.narrate())
    pid = w.plan()["plan_id"]
    w.ok("POST", f"/api/plans/{pid}/ai", json={"artifact_id": artifact["artifact_id"]})
    w.ok("POST", f"/api/datasets/{w.dataset_id}/plans/{pid}/freeze")
    w.client.get(f"/api/groups/{w.group_id}/assets/{MD5['a']}")
    db = w.data_dir / "qq_chat_report.db"

    w.ok("DELETE", f"/api/imports/{w.import_id}")
    left = _group_rows(db)
    ai_tables = {"ai_runs", "ai_previews", "ai_job_batches", "ai_artifacts", "vlm_captions"}
    assert ai_tables.isdisjoint(left)
    # The frozen report owns its copy of the text and survives (ADR-004).
    bundle = w.ok("GET", f"/api/plans/{pid}/preview")["bundle"]
    assert {"stage", "award"} <= {s["kind"] for s in bundle["aiSections"]}

    url = f"/api/groups/{w.group_id}"
    assert w.error("DELETE", url) == "GROUP_HAS_FROZEN_REPORTS"
    res = w.ok("DELETE", url, params={"delete_frozen_plans": True})
    assert res == {"deleted": True, "frozen_reports_deleted": 1}
    assert set(_group_rows(db)) <= {"schema_migrations", "ai_settings", "ai_configs"}
    assert not [p for p in (w.data_dir / "thumbnails").iterdir() if p.is_file()]
    assert w.ok("GET", "/api/groups") == []
