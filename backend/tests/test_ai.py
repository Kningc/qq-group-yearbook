"""Acceptance tests (ADR-005). Everything runs in process: no request leaves the machine."""

from __future__ import annotations

import asyncio
import io
import json
import re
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
    user_text,
)

ALICE, BOB, CAROL, DAVE, EVE = (f"uid:u_{n}_ai" for n in ("alice", "bob", "carol", "dave", "eve"))
TEXT, VISION = "ondemand", "vlm"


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

    def slot(self, slot: str, **changes: Any) -> Any:
        return self.ok("PATCH", f"/api/ai/config/slots/{slot}", json=changes)

    def configure(self) -> None:
        self.ok("PATCH", "/api/ai/config", json={"enabled": True, "max_budget_tokens": 200_000})
        for slot in (TEXT, VISION):
            self.slot(slot, base_url=BASE_URL, model=f"model-{slot}", api_key=API_KEY)

    @property
    def grant_url(self) -> str:
        return f"/api/groups/{self.group_id}/ai/grant"

    def grant_body(self) -> dict[str, Any]:
        config = self.ok("GET", "/api/ai/config")
        return {
            "endpoints": [
                {k: s[k] for k in ("slot", "base_url", "model")}
                for s in config["slots"]
                if s["configured"]
            ],
            "max_tokens": config["max_budget_tokens"],
        }

    def enable(self) -> None:
        self.configure()
        self.ok("PUT", self.grant_url, json=self.grant_body())

    @property
    def generate_url(self) -> str:
        return f"/api/datasets/{self.dataset_id}/ai/generate"

    def generate(self, kind: str, *targets: str, **options: Any) -> Any:
        body = {"kind": kind, "targets": list(targets), **options}
        return self.job(self.ok("POST", self.generate_url, json=body))

    def job(self, job: Any) -> Any:
        return self.ok("GET", f"/api/ai/jobs/{job['job_id']}")

    def resume(self, job: Any, *accepted: Any) -> Any:
        rows = [{k: b[k] for k in ("batch_id", "preview_hash")} for b in accepted]
        self.ok("POST", f"/api/ai/jobs/{job['job_id']}/resume", json={"accepted": rows})
        return self.job(job)

    @property
    def notes_url(self) -> str:
        return f"/api/datasets/{self.dataset_id}/ai/notes"

    def notes(self, kind: str) -> dict[str, Any]:
        rows = self.ok("GET", self.notes_url, params={"kind": kind})
        return {n["target_id"]: n for n in rows}

    def change(self, kind: str, target: str, **changes: Any) -> Any:
        return self.ok("PATCH", self.notes_url, json={"kind": kind, "target_id": target, **changes})

    def events(self) -> list[str]:
        found = self.ok("GET", f"/api/datasets/{self.dataset_id}/events")["events"]
        return [e["event_id"].removeprefix("evt_") for e in found]

    def plan(self, **body: Any) -> Any:
        return self.ok("POST", f"/api/datasets/{self.dataset_id}/plans", json=body)

    def plan_url(self, plan: Any) -> str:
        return f"/api/datasets/{self.dataset_id}/plans/{plan['plan_id']}"

    def bundle(self, plan: Any) -> Any:
        return self.ok("GET", f"/api/plans/{plan['plan_id']}/preview")["bundle"]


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


PAIR = "|".join(sorted((ALICE, DAVE)))


def pair_answer(**changes: Any) -> Any:
    """Every request gets the usual answer with these fields changed."""
    return lambda phase, body: {**default(phase, body), **changes}


# ---- 1. nothing leaves the machine without permission --------------------------------------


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
        assert client.get("/api/ai/config").json()["enabled"] is False
        assert client.get("/api/health").json()["ai_enabled"] is False
        for kind in ("moment", "term", "image", "report"):
            resp = client.post(
                f"/api/datasets/{ds}/ai/generate", json={"kind": kind, "targets": ["x"]}
            )
            assert resp.json()["error"]["code"] == "AI_DISABLED"

        assert client.get(f"/api/datasets/{ds}/metrics/all").status_code == 200
        plan = client.post(f"/api/datasets/{ds}/plans", json={}).json()
        frozen = client.post(f"/api/datasets/{ds}/plans/{plan['plan_id']}/freeze").json()
        assert frozen["version_pins"]["ai_artifact_version"] == "none"
        preview = client.get(f"/api/plans/{plan['plan_id']}/preview").json()["bundle"]
        assert preview["aiSections"] == [] and len(preview["cards"]) >= 6
        for kind in ("html", "zip"):
            assert client.post(f"/api/plans/{plan['plan_id']}/export/{kind}").status_code == 200
    assert attempts == []


def test_nothing_is_sent_before_the_group_is_allowed(world: World) -> None:
    w = world
    w.configure()
    body = {"kind": "pair", "targets": [PAIR]}
    assert w.error("POST", w.generate_url, json=body) == "AI_GRANT_NEEDED"
    state = w.ok("GET", w.grant_url)
    assert state["granted"] is False and state["problem"]

    # Permission is only for what the dialog showed.
    stale = w.grant_body()
    stale["endpoints"][0]["model"] = "something-else"
    assert w.error("PUT", w.grant_url, json=stale) == "AI_GRANT_NEEDED"
    stale = {**w.grant_body(), "max_tokens": 1}
    assert w.error("PUT", w.grant_url, json=stale) == "AI_GRANT_NEEDED"
    assert w.llm.calls == []

    w.ok("PUT", w.grant_url, json=w.grant_body())
    assert w.generate("pair", PAIR)["status"] == "SUCCEEDED"
    assert len(w.llm.calls) == 1

    w.ok("DELETE", w.grant_url)
    assert w.error("POST", w.generate_url, json=body) == "AI_GRANT_NEEDED"
    assert len(w.llm.calls) == 1


@pytest.mark.parametrize("change", ["model", "base_url", "budget", "off"])
def test_permission_ends_when_what_it_covered_changes(world: World, change: str) -> None:
    w = world
    w.enable()
    if change == "model":
        w.slot(TEXT, model="another")
    elif change == "base_url":
        w.slot(TEXT, base_url="https://elsewhere.invalid/v1", api_key=API_KEY)
    elif change == "budget":
        w.ok("PATCH", "/api/ai/config", json={"max_budget_tokens": 900_000})
    else:
        w.ok("PATCH", "/api/ai/config", json={"enabled": False})
    code = w.error("POST", w.generate_url, json={"kind": "pair", "targets": [PAIR]})
    assert code == ("AI_DISABLED" if change == "off" else "AI_GRANT_NEEDED")
    assert w.llm.calls == []


def test_lower_limits_and_new_tone_need_no_new_permission(world: World) -> None:
    w = world
    w.enable()
    w.ok("PATCH", "/api/ai/config", json={"max_budget_tokens": 100_000, "tone": "warm"})
    w.slot(TEXT, max_output_tokens=3_000)
    assert w.generate("pair", PAIR)["status"] == "SUCCEEDED"
    assert "老朋友翻旧相册" in w.llm.calls[0]["messages"][0]["content"]


def test_pictures_need_a_permission_that_names_them(world: World) -> None:
    w = world
    w.configure()
    body = w.grant_body()
    body["endpoints"] = [e for e in body["endpoints"] if e["slot"] == TEXT]
    state = w.ok("PUT", w.grant_url, json=body)
    assert state["problem"] is None and state["image_problem"]
    request = {"kind": "image", "targets": [MD5["a"]]}
    assert w.error("POST", w.generate_url, json=request) == "AI_GRANT_NEEDED"
    assert w.llm.calls == []


def test_gateway_itself_refuses_without_a_genuine_ticket(world: World) -> None:
    """Even code that skips the services cannot send: forged and reused tickets fail."""
    from app.ai.preview_binder import DispatchTicket, HashPreviewBinder, hashes
    from app.domain.errors import AiDisabledError, AiGrantError, UnverifiedAiDispatchError

    w = world
    container = w.client.app.state.container  # type: ignore[attr-defined]
    w.enable()
    job = w.generate("pair", PAIR)
    request = container.ai_run_service.view(job["job_id"]).batches[0].request
    grant = container.ai_grant_service.current(w.group_id)
    w.llm.calls.clear()

    def send(req: Any, ticket: Any) -> None:
        asyncio.run(container.ai_gateway.complete(req, ticket, timeout_s=5))

    genuine = container.ai_binder.ticket(request, grant)
    foreign = HashPreviewBinder().ticket(request, grant)
    forged = DispatchTicket(hashes(request)[0], None, "0" * 64)
    other = request.model_copy(update={"model": "another-model"})
    for req, ticket in (
        (request, None),
        (request, forged),
        (request, foreign),
        (other, genuine),
    ):
        with pytest.raises(UnverifiedAiDispatchError):
            send(req, ticket)
    with pytest.raises(AiGrantError):
        container.ai_binder.ticket(other, grant)
    assert w.llm.calls == []
    send(request, genuine)
    assert len(w.llm.calls) == 1
    w.ok("PATCH", "/api/ai/config", json={"enabled": False})
    with pytest.raises(AiDisabledError):
        send(request, genuine)


def test_every_bound_item_changes_the_hash() -> None:
    from app.ai.preview_binder import hashes
    from app.domain.ai_models import AiRequest, AiSlot, PrivacyRisk

    base = AiRequest(
        slot=AiSlot.VISION,
        phase="image",
        base_url=BASE_URL,
        model="m",
        body={"messages": [{"role": "user", "content": "x"}]},
        asset_hashes=("a" * 64,),
        source_fingerprint="f",
    )
    text, image = hashes(base)
    for change in (
        {"body": {"messages": [{"role": "user", "content": "y"}]}},
        {"base_url": "https://other.invalid/v1"},
        {"model": "n"},
        {"source_fingerprint": "g"},
        {"risks": (PrivacyRisk(kind="contact", excerpt="1"),)},
    ):
        assert hashes(base.model_copy(update=change))[0] != text
    swapped = hashes(base.model_copy(update={"asset_hashes": ("b" * 64,)}))
    assert swapped[0] == text and swapped[1] != image


def test_queued_requests_stop_when_anything_behind_them_changes(world: World) -> None:
    """The first answer arrives, then a member is hidden: the rest of the queue stays here."""
    w = world
    w.enable()
    w.slot(TEXT, concurrency=1)

    def _hide(phase: str, body: dict[str, Any]) -> Any:
        with sqlite3.connect(w.data_dir / "qq_chat_report.db") as conn:
            conn.execute("UPDATE groups SET identity_version = identity_version + 1")
        return default(phase, body)

    w.llm.override = _hide
    job = w.generate("moment", *w.events())
    states = [b["status"] for b in job["batches"]]
    assert states[0] == "succeeded" and set(states[1:]) == {"failed"}
    assert len(w.llm.calls) == 1


def test_a_request_changed_in_storage_is_not_sent(world: World) -> None:
    from app.storage.codec import compress_json, decompress_json

    w = world
    w.enable()
    w.llm.override = lambda _p, _b: httpx.Response(500)
    job = w.generate("pair", PAIR)
    assert job["status"] == "FAILED"
    with sqlite3.connect(w.data_dir / "qq_chat_report.db") as conn:
        blob = conn.execute("SELECT request_zstd FROM ai_previews").fetchone()[0]
        request = decompress_json(blob)
        request["model"] = "model-elsewhere"
        request["body"]["messages"][1]["content"] += "\n追加内容"
        conn.execute("UPDATE ai_previews SET request_zstd = ?", (compress_json(request),))
        conn.execute("UPDATE ai_previews SET preview_hash = 'x'")
    w.llm.override, sent = None, len(w.llm.calls)
    container = w.client.app.state.container  # type: ignore[attr-defined]
    service = container.ai_run_service
    ids = [b.batch_id for b in service.view(job["job_id"]).batches]
    container.job_runner.retry(job["job_id"])
    container.job_runner.start(job["job_id"])
    service._runs.claim(ids)
    service.execute(job["job_id"], ids)
    assert w.job(job)["batches"][0]["error_code"] == "UNVERIFIED_AI_DISPATCH"
    assert len(w.llm.calls) == sent


# ---- 2. what masking leaves behind ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kind"), [(" 联系 a.b@example.org", "contact"), (" 看\u200b这里", "invisible")]
)
def test_what_masking_missed_is_sent_only_after_its_own_confirmation(
    world: World, monkeypatch: pytest.MonkeyPatch, text: str, kind: str
) -> None:
    """The last look holds even when a path forgets the cleaning, and leaves it to the user."""
    from app.services import ai_requests

    w = world
    w.enable()
    build = ai_requests.prompts.text_request

    def leaky(*args: Any, **kwargs: Any) -> Any:
        return build(*args, **{**kwargs, "user": kwargs["user"] + text})

    monkeypatch.setattr(ai_requests.prompts, "text_request", leaky)
    job = w.generate("pair", PAIR)
    assert job["status"] == "PAUSED" and w.llm.calls == []
    waiting = job["batches"][0]
    assert waiting["status"] == "awaiting" and {r["kind"] for r in waiting["risks"]} == {kind}
    resume = f"/api/ai/jobs/{job['job_id']}/resume"
    assert w.error("POST", resume, json={"accepted": []}) == "DOMAIN_ERROR"
    wrong = [{"batch_id": waiting["batch_id"], "preview_hash": "0" * 64}]
    assert w.error("POST", resume, json={"accepted": wrong}) == "UNVERIFIED_AI_DISPATCH"
    assert w.llm.calls == []
    # It is still there after leaving the page.
    assert [j["job_id"] for j in w.ok("GET", f"/api/groups/{w.group_id}/ai/jobs")] == [
        job["job_id"]
    ]
    assert w.resume(job, waiting)["status"] == "SUCCEEDED"
    assert text in user_text(w.llm.calls[0]) and PAIR in w.notes("pair")


def test_outbound_text_and_storage_hold_no_identity(world: World) -> None:
    w = world
    w.enable()
    w.generate("moment", *w.events())
    w.generate("pair", PAIR)
    w.generate("member", ALICE, BOB, CAROL)
    w.generate("term")
    w.generate("compare", "2026-01-01~2026-01-20|2026-02-01~2026-02-20")
    plan = w.plan()
    w.generate("report", plan["plan_id"], awards=True, theatre=True)
    w.generate("mbti", ALICE)
    w.generate("page", *(f"{plan['plan_id']}|{mk}" for mk in (ALICE, BOB)))
    sent = w.llm.sent_text
    assert "P01" in sent and "接龙" in sent
    for secret in SECRETS:
        assert secret not in sent, f"leaked: {secret}"
    assert "合成叙事群" not in sent and "msg_00" not in sent
    # The forged placeholder in the chat was defused before it could mean anything.
    assert "{{member:" not in sent

    shown = w.notes("pair")[PAIR]
    assert "先起了头" in shown["text"] and "P0" not in shown["text"]
    with sqlite3.connect(w.data_dir / "qq_chat_report.db") as conn:
        stored = conn.execute("SELECT note_json FROM ai_notes").fetchall()
    named = [r[0] for r in stored if "爱丽丝" in r[0] or "P01" in r[0]]
    assert named == [], named[0][:1500]


def test_api_key_never_leaves_its_local_file(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    w = world
    caplog.set_level("DEBUG")
    w.enable()
    config = w.client.get("/api/ai/config").text
    assert API_KEY not in config and '"has_api_key":true' in config and "••••cdef" in config
    w.generate("pair", PAIR)
    assert w.llm.headers[0]["authorization"] == f"Bearer {API_KEY}"
    assert API_KEY not in w.llm.sent_text and API_KEY not in json.dumps(w.notes("pair"))

    # An upstream that echoes the key in its error must not get it into ours.
    w.llm.override = lambda _p, _b: httpx.Response(401, text=f"bad key {API_KEY}")
    job = w.generate("member", ALICE)
    assert job["status"] == "FAILED" and job["batches"][0]["error_code"] == "HTTP_401"
    assert API_KEY not in json.dumps(job)

    # Neither may a rejected settings request.
    bad = w.client.patch(
        f"/api/ai/config/slots/{TEXT}", json={"api_key": API_KEY, "concurrency": 99, "oops": 1}
    )
    assert bad.status_code == 422 and API_KEY not in bad.text
    refused = {tuple(e["loc"]): e["limits"] for e in bad.json()["detail"]}
    assert refused[("body", "concurrency")] == {"le": 8}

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
        code = w.error("PATCH", f"/api/ai/config/slots/{TEXT}", json=body)
        assert code == "AI_CONFIG_INVALID"
        kept = w.ok("GET", "/api/ai/config")["slots"][0]
        assert kept["base_url"] == BASE_URL and kept["has_api_key"]

    # Pointing the model at another server must not hand it the old key.
    moved = w.slot(TEXT, base_url="https://attacker.invalid/v1")
    assert moved["has_api_key"] is False
    for url in ("http://llm.example.com/v1", "https://u:p@h.com/v1", "ftp://h", "https://h/?k=1"):
        code = w.error("PATCH", f"/api/ai/config/slots/{TEXT}", json={"base_url": url})
        assert code == "AI_CONFIG_INVALID", url
    assert w.slot(TEXT, base_url="http://127.0.0.1:11434/v1")["configured"]


def test_changing_the_key_removes_the_copies_of_earlier_versions(world: World) -> None:
    w = world
    w.configure()
    secrets = w.client.app.state.container.ai_config_service._secrets  # type: ignore[attr-defined]
    for old in ("microcopy", "map", "reduce"):
        secrets.put(old, "https://llm.stub.invalid:443", API_KEY)
    w.slot(TEXT, clear_api_key=True)
    raw = json.loads((w.data_dir / "secrets" / "ai_keys.json").read_text())
    assert set(raw) == {VISION}


# ---- 3. answers ----------------------------------------------------------------------------


def test_a_reading_stays_on_its_page_and_can_be_changed_and_taken_back(world: World) -> None:
    w = world
    w.enable()
    assert w.notes("pair") == {}
    w.generate("pair", "|".join((DAVE, ALICE)))  # either order means the same two people
    note = w.notes("pair")[PAIR]
    assert note["title"] == "剧本杀开场记" and note["quip"] and note["read_messages"] >= 10
    assert note["quotes"][0]["sender"] in {"爱丽丝", "鲍勃", "卡罗尔", "戴夫"}
    assert not note["hidden"] and not note["can_undo"]

    # By hand: names become placeholders, so a later rename reaches them.
    note = w.change("pair", PAIR, title="  爱丽丝\u200b专属接话员 ")
    assert note["title"] == "爱丽丝专属接话员" and note["edited"] and note["can_undo"]
    w.ok(
        "PATCH",
        f"/api/groups/{w.group_id}/members/{ALICE}",
        json={"custom_display_name": "小爱"},
    )
    assert w.notes("pair")[PAIR]["title"] == "小爱专属接话员"

    # Another version replaces it, and one step back brings the edit back.
    w.llm.override = pair_answer(title="新的一版")
    w.generate("pair", PAIR)
    assert w.notes("pair")[PAIR]["title"] == "新的一版"
    assert w.change("pair", PAIR, undo=True)["title"] == "小爱专属接话员"
    assert w.change("pair", PAIR, undo=True)["title"] == "新的一版"

    assert w.change("pair", PAIR, hidden=True)["hidden"]
    assert w.notes("pair")[PAIR]["hidden"]
    body = {"kind": "pair", "target_id": "a|b", "title": "x"}
    assert w.error("PATCH", w.notes_url, json=body) == "NOT_FOUND"
    removed = w.ok("DELETE", f"/api/groups/{w.group_id}/ai/notes")["removed"]
    assert removed == 1 and w.notes("pair") == {}


def test_answers_are_checked_against_what_was_sent(world: World) -> None:
    """Made-up numbers and people are sent back once; invented quotes lose their marks."""
    w = world
    w.enable()

    def _first_wrong(phase: str, body: dict[str, Any]) -> Any:
        good = default(phase, body)
        if len(body["messages"]) > 2:
            return good
        return {**good, "text": "P77 一共说了 98765 条。"}

    w.llm.override = _first_wrong
    job = w.generate("pair", PAIR)
    assert job["status"] == "SUCCEEDED" and len(w.llm.calls) == 2
    complaint = w.llm.calls[1]["messages"][3]["content"]
    assert "P77" in complaint and "98765" in complaint
    assert w.llm.calls[1]["messages"][:2] == w.llm.calls[0]["messages"]
    assert job["spent_tokens"] == 300

    # Still wrong the second time: nothing is shown, and the page keeps what it had.
    before = w.notes("pair")
    w.llm.override = pair_answer(text="一共说了 98765 条。")
    job = w.generate("pair", PAIR)
    assert job["status"] == "FAILED" and job["batches"][0]["error_code"] == "UNUSABLE_ANSWER"
    assert w.notes("pair") == before

    def _quotes(phase: str, body: dict[str, Any]) -> Any:
        alias, _who, said = next(r for r in chat_lines(body) if len(r[2]) > 8)
        return {
            **default(phase, body),
            "text": f"有人说「{said}」，也有人回「我从来没有说过这句话」（{alias}）。",
            "quotes": [{"id": alias, "text": said}, {"id": alias, "text": "我也没有说过这句"}],
        }

    w.llm.override = _quotes
    w.generate("pair", PAIR)
    note = w.notes("pair")[PAIR]
    assert len(note["quotes"]) == 1 and f"「{note['quotes'][0]['text']}」" in note["text"]
    assert "回我从来没有说过这句话。" in note["text"]


def test_quotes_leave_out_the_mark_of_a_reply(world: World) -> None:
    w = world
    w.enable()

    def _reply(phase: str, body: dict[str, Any]) -> Any:
        alias, _who, said = next(r for r in chat_lines(body) if r[2].startswith("[回复 "))
        return {**default(phase, body), "quotes": [{"id": alias, "text": said}]}

    w.llm.override = _reply
    w.generate("pair", "|".join(sorted((ALICE, BOB))))
    [quote] = next(iter(w.notes("pair").values()))["quotes"]
    assert quote["text"] == "@鲍勃 你看看这个"


def test_numbers_and_dates_from_the_chat_are_fine(world: World) -> None:
    w = world
    w.enable()
    w.llm.override = pair_answer(text="1 月 11 日那晚，接龙一路接到第 23 棒。")
    event = next(e for e in w.events() if w.generate("moment", e)["status"] == "SUCCEEDED")
    assert "23 棒" in w.notes("moment")[event]["text"]


def test_words_are_judged_and_explained(world: World) -> None:
    w = world
    w.enable()
    w.generate("term")
    notes = w.notes("term")
    assert notes["剧本"]["keep"] and notes["剧本"]["text"] == "群里的固定话题"
    assert notes["剧本"]["quip"] == "写了一年，还停在第一页"
    ordinary = [t for t, n in notes.items() if not n["keep"]]
    assert ordinary and all(notes[t]["text"] == "" for t in ordinary)
    assert w.change("term", ordinary[0], keep=True)["keep"]

    # An invented number costs the comment, not the explanation next to it.
    row = {"id": "t01", "keep": True, "text": "老话题", "quip": "说了 98765 遍"}
    w.llm.override = lambda _phase, _body: {"terms": [row]}
    w.generate("term", "剧本")
    assert (w.notes("term")["剧本"]["text"], w.notes("term")["剧本"]["quip"]) == ("老话题", "")


def test_a_highlight_and_an_event_of_the_same_conversation_share_their_words(world: World) -> None:
    w = world
    w.enable()
    span = w.events()[0]
    job = w.generate("moment", f"evt_{span}", f"hl_{span}")
    assert len(job["batches"]) == 1 and set(w.notes("moment")) == {span}


def test_group_story_is_written_from_moments_that_were_read(world: World) -> None:
    w = world
    w.enable()
    body = {"kind": "overview", "targets": []}
    assert w.error("POST", w.generate_url, json=body) == "AI_INSUFFICIENT_SAMPLE"
    found = w.ok("GET", f"/api/datasets/{w.dataset_id}/highlights/candidates")["candidates"]
    w.generate("moment", *w.events(), *(c["candidate_id"] for c in found[:3]))
    w.llm.calls.clear()
    assert w.generate("overview")["status"] == "SUCCEEDED"
    assert "剧本杀开场记" in user_text(w.llm.calls[0]) and not chat_lines(w.llm.calls[0])
    assert w.notes("overview")["group"]["title"] == "剧本未完"


def test_people_who_hardly_spoke_get_no_portrait(world: World) -> None:
    w = world
    w.enable()
    for body in (
        {"kind": "member", "targets": [EVE]},
        {"kind": "pair", "targets": ["|".join(sorted((ALICE, EVE)))]},
    ):
        assert w.error("POST", w.generate_url, json=body) == "AI_INSUFFICIENT_SAMPLE"
    # In a longer list they are simply left out.
    w.generate("member", ALICE, EVE)
    assert set(w.notes("member")) == {ALICE}


# ---- 4. runs -------------------------------------------------------------------------------


def test_finished_parts_are_kept_and_the_rest_can_be_tried_again(world: World) -> None:
    w = world
    w.enable()
    w.slot(TEXT, concurrency=1)
    events = w.events()
    w.llm.override = lambda p, b: default(p, b) if len(w.llm.calls) == 1 else httpx.Response(500)
    job = w.generate("moment", *events)
    assert job["status"] == "FAILED" and len(w.notes("moment")) == 1
    w.llm.override, sent = None, len(w.llm.calls)
    job = w.resume(job)
    assert job["status"] == "SUCCEEDED" and set(w.notes("moment")) == set(events)
    assert len(w.llm.calls) == sent + len(events) - 1


def test_the_budget_is_never_exceeded(world: World) -> None:
    w = world
    w.enable()
    w.slot(TEXT, concurrency=1, max_output_tokens=4_000)
    w.ok("PATCH", "/api/ai/config", json={"max_budget_tokens": 9_000})
    w.llm.override = lambda p, b: httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(default(p, b))}}],
            "usage": {"prompt_tokens": 1_000, "completion_tokens": 3_900},
        },
    )
    job = w.generate("moment", *w.events())
    states = [b["status"] for b in job["batches"]]
    assert states[0] == "succeeded" and "skipped_budget" in states
    assert job["spent_tokens"] <= 9_000 and job["status"] == "FAILED"


def test_a_cut_off_answer_succeeds_after_raising_the_limit(world: World) -> None:
    w = world
    w.enable()
    w.slot(TEXT, max_output_tokens=2_000)

    def _short(phase: str, body: dict[str, Any]) -> Any:
        if body["max_tokens"] > 2_000:
            return None
        usage = {
            "prompt_tokens": 700,
            "completion_tokens": 2_000,
            "completion_tokens_details": {"reasoning_tokens": 1_900},
        }
        cut = {"message": {"content": ""}, "finish_reason": "length"}
        return httpx.Response(200, json={"choices": [cut], "usage": usage})

    w.llm.override = _short
    job = w.generate("pair", PAIR)
    assert job["batches"][0]["error_code"] == "THINKING_USED_OUTPUT"
    assert job["spent_tokens"] == 2_700 and len(w.llm.calls) == 1
    w.slot(TEXT, max_output_tokens=6_000)
    assert w.resume(job)["status"] == "SUCCEEDED"


def test_interrupted_run_can_be_resumed_after_restart(world: World) -> None:
    w = world
    w.enable()
    w.llm.override = lambda _p, _b: httpx.Response(500)
    job = w.generate("pair", PAIR)
    with sqlite3.connect(w.data_dir / "qq_chat_report.db") as conn:
        conn.execute("UPDATE jobs SET status = 'RUNNING' WHERE job_id = ?", (job["job_id"],))
        conn.execute("UPDATE ai_job_batches SET status = 'running'")
    fresh = StubLlm()
    app = create_app(AppConfig(data_dir=w.data_dir), ai_transport=fresh.transport)
    with TestClient(app) as client:
        shown = client.get(f"/api/ai/jobs/{job['job_id']}").json()
        assert (shown["status"], shown["batches"][0]["error_code"]) == ("FAILED", "INTERRUPTED")
        client.post(f"/api/ai/jobs/{job['job_id']}/resume", json={})
        assert client.get(f"/api/ai/jobs/{job['job_id']}").json()["status"] == "SUCCEEDED"
    assert len(fresh.calls) == 1


def test_a_cancelled_run_sends_nothing_more(world: World) -> None:
    w = world
    w.enable()
    w.slot(TEXT, concurrency=1)
    container = w.client.app.state.container  # type: ignore[attr-defined]

    def _cancel(phase: str, body: dict[str, Any]) -> Any:
        runner = container.job_runner
        running = [j for j in runner.list_recent() if j.status.value == "RUNNING"]
        runner.cancel(running[0].job_id)
        return default(phase, body)

    w.llm.override = _cancel
    job = w.generate("moment", *w.events())
    assert job["status"] == "CANCELLED" and len(w.llm.calls) == 1
    # What had already been paid for is kept.
    assert len(w.notes("moment")) == 1


def test_usage_lists_what_was_spent(world: World) -> None:
    w = world
    w.enable()
    w.generate("pair", PAIR)
    rows = w.ok("GET", f"/api/groups/{w.group_id}/ai/usage")
    assert [(r["kind"], r["sent"], r["spent_tokens"], r["current"]) for r in rows] == [
        ("pair", 1, 150, True)
    ]


# ---- 5. reports ----------------------------------------------------------------------------


def card(bundle: Any, card_id: str) -> Any:
    return next(c for c in bundle["cards"] if c["id"] == card_id)


def test_reports_take_over_the_words_of_the_pages(world: World) -> None:
    w = world
    w.enable()
    plan = w.plan()
    plain = w.bundle(plan)
    assert all(not h.get("ai") for h in card(plain, "events-highlights")["highlights"])
    w.generate("moment", *w.events())
    w.generate("member", ALICE)
    w.generate("term")
    event = w.events()[0]
    w.change("moment", event, quip="手改过的一句")

    bundle = w.bundle(plan)
    moments = card(bundle, "events-highlights")["highlights"]
    assert moments[0]["ai"] and moments[0]["title"] == "剧本杀开场记" and moments[0]["quotes"]
    assert "手改过的一句" in {m["quip"] for m in moments}
    words = card(bundle, "topics-words")["rankings"]
    assert words[0]["label"] == "剧本" and words[0]["note"] == "写了一年，还停在第一页"
    assert "被提到最多" not in card(bundle, "topics-words")["summaryText"] or (
        "剧本" in card(bundle, "topics-words")["summaryText"]
    )
    intro = {p["displayName"]: p["intro"] for p in bundle["personalBundles"]}
    assert intro["爱丽丝"]["title"] and intro["鲍勃"] is None

    assert "群里的固定话题" not in json.dumps(bundle, ensure_ascii=False)

    # A word explained by an older version has no comment: the explanation does not stand in for it.
    w.change("term", "剧本", quip="")
    without = card(w.bundle(plan), "topics-words")["rankings"][0]
    assert without["label"] == "剧本" and not without.get("note")
    w.generate("term", "剧本")
    assert card(w.bundle(plan), "topics-words")["rankings"][0]["note"]

    # Back to the original on the page, and it is gone from the report as well.
    w.change("moment", event, hidden=True)
    assert "手改过的一句" not in json.dumps(w.bundle(plan), ensure_ascii=False)

    # A draft that hid the copy of older versions still shows the words of the pages.
    old = {"ai_content": {"sections": [], "show_interpretation": False}}
    w.ok("PUT", w.plan_url(plan), json=old)
    assert any(h.get("ai") for h in card(w.bundle(plan), "events-highlights")["highlights"])
    blocks = w.ok("GET", f"/api/plans/{plan['plan_id']}/choices")["cards"]
    offered = next(b for c in blocks for b in c["blocks"] if b["id"] == "moments")["candidates"]
    assert "剧本杀开场记" in {c["label"] for c in offered} and any(c["about"] for c in offered)

    # One switch leaves all of it out.
    off = {"ai_content": {"sections": [], "show_page_words": False}}
    w.ok("PUT", w.plan_url(plan), json=off)
    assert not any(h.get("ai") for h in card(w.bundle(plan), "events-highlights")["highlights"])


def test_frozen_report_keeps_its_words_and_follows_names(
    world: World,
) -> None:
    w = world
    w.enable()
    w.llm.override = lambda phase, body: (
        {**default(phase, body), "text": "P01 起了头，P02 接着往下说。"}
        if phase in {"moment", "member"}
        else None
    )
    w.generate("moment", *w.events())
    w.generate("member", ALICE, BOB)
    plan = w.plan()
    pid = plan["plan_id"]
    w.ok("POST", f"/api/datasets/{w.dataset_id}/plans/{pid}/freeze")
    w.ok("DELETE", f"/api/groups/{w.group_id}/ai/notes")  # frozen reports stand on their own

    def export() -> tuple[str, Any]:
        """Everything a recipient could read, from both formats."""
        html = w.client.post(f"/api/plans/{pid}/export/html").text
        raw = w.client.post(f"/api/plans/{pid}/export/zip").content
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            site = "".join(zf.read(n).decode("utf-8", "ignore") for n in zf.namelist())
        return html + site, w.bundle(plan)

    text, _ = export()
    assert "爱丽丝 起了头" in text
    for secret in (CANARY, "u_alice_ai", "310001", "{{member:", "msg_00"):
        assert secret not in text, secret

    url = f"/api/groups/{w.group_id}/members/{ALICE}"
    w.ok("PATCH", url, json={"custom_display_name": "新名字"})
    text, _ = export()
    assert "新名字 起了头" in text and "爱丽丝 起了头" not in text

    # Hide: her page and her quotes go, other mentions become an anonymous code.
    w.ok("PATCH", url, json={"hide_in_share": True})
    text, bundle = export()
    for name in ("新名字", "爱丽丝"):
        assert name not in text, name
    assert "成员#01 起了头，鲍勃" in text
    quotes = [q for h in card(bundle, "events-highlights")["highlights"] for q in h["quotes"]]
    assert all(q["sender"] != "成员#01" for q in quotes)

    w.ok("PATCH", url, json={"hide_in_share": False})
    assert "新名字 起了头" in export()[0]


def test_anonymous_reports_cover_ai_words(world: World) -> None:
    w = world
    w.enable()
    w.generate("moment", *w.events())
    w.generate("pair", PAIR)
    plan = w.plan(privacy_options={"anonymous_mode": True})
    html = w.client.post(f"/api/plans/{plan['plan_id']}/export/html").text
    assert "剧本杀开场记" in html
    for name in ("爱丽丝", "鲍勃", "卡罗尔", "戴夫", "伊芙"):
        assert name not in html


def test_help_with_a_report_is_a_proposal_until_it_is_saved(world: World) -> None:
    w = world
    w.enable()
    w.generate("moment", *w.events())
    plan = w.plan()
    pid = plan["plan_id"]
    w.generate("report", pid, awards=True, theatre=True, theatre_world="海边灯塔")
    assert "海边灯塔" in w.llm.calls[-1]["messages"][0]["content"]
    assert not chat_lines(w.llm.calls[-1])  # candidates and stories, no raw chat
    data = w.notes("report")[pid]["data"]
    choices = w.ok("GET", f"/api/plans/{pid}/choices")["cards"]
    offered = {
        f"{c['card_id']}/{b['id']}": {x["key"] for x in b["candidates"]}
        for c in choices
        for b in c["blocks"]
    }
    assert data["picks"] and all(set(v) <= offered[k] for k, v in data["picks"].items())
    assert data["quips"]["group-overview"] and data["epilogue"]
    award = data["awards"][0]
    assert award["member_key"].startswith("uid:") and data["theatre"]["lines"]
    assert w.ok("GET", f"/api/plans/{pid}")["ai_content"]["sections"] == []

    sections = [
        {
            "section_id": "a1",
            "kind": "award",
            "title": award["title"],
            "text": award["text"],
            "subject_member_key": award["member_key"],
        },
        {
            "section_id": "t1",
            "kind": "theatre",
            "title": "黄昏",
            "text": "",
            "lines": data["theatre"]["lines"],
        },
        {"section_id": "x1", "kind": "chronicle", "title": "编的", "text": "不该有的事实"},
    ]
    saved = w.ok("PUT", w.plan_url(plan), json={"ai_content": {"sections": sections}})
    assert [s["kind"] for s in saved["ai_content"]["sections"]] == ["award", "theatre"]
    shown = {s["kind"]: s for s in w.bundle(plan)["aiSections"]}
    assert shown["award"]["subject"] and shown["theatre"]["lines"]
    off = {"ai_content": {"sections": sections[:2], "show_theatre": False}}
    w.ok("PUT", w.plan_url(plan), json=off)
    assert [s["kind"] for s in w.bundle(plan)["aiSections"]] == ["award"]

    w.ok("POST", f"/api/datasets/{w.dataset_id}/plans/{pid}/freeze")
    body = {"kind": "report", "targets": [pid]}
    assert w.error("POST", w.generate_url, json=body) == "FROZEN_PLAN_IMMUTABLE"


def test_a_personal_page_is_put_together_for_its_owner(world: World) -> None:
    w = world
    w.enable()
    w.generate("member", ALICE)
    plan = w.plan()
    pid = plan["plan_id"]
    alice, bob = f"{pid}|{ALICE}", f"{pid}|{BOB}"
    job = w.generate("page", alice, bob)
    assert job["status"] == "SUCCEEDED" and len(job["batches"]) == 2
    first, second = (user_text(c) for c in w.llm.calls[-2:])
    assert "已经写好的小传" in first + second and "这一页的主人：P" in first
    # Only what the owner said stands under a word.
    owner = re.search(r"主人：(P\d+)", first)
    assert owner and set(re.findall(r"^    (P\d+)：", first, re.M)) == {owner.group(1)}

    data = w.notes("page")[alice]["data"]
    offered = {
        f"{c['card_id']}/{b['id']}": {x["key"] for x in b["candidates"]}
        for c in w.ok("GET", f"/api/plans/{pid}/choices", params={"member_key": ALICE})["cards"]
        for b in c["blocks"]
    }
    assert data["picks"] and all(set(v) <= offered[k] for k, v in data["picks"].items())
    assert data["quips"]["personal-overview"] and data["remarks"] and data["epilogue"]
    # Nothing is in the report before the user takes it.
    usual = {p["displayName"]: p for p in w.bundle(plan)["personalBundles"]}
    assert usual["爱丽丝"]["epilogue"].startswith("谢谢爱丽丝")

    words = {
        "quips": {**data["quips"], "personal-rhythm": "鲍勃一来你就在。"},
        "remarks": data["remarks"],
        "epilogue": data["epilogue"],
    }
    award = {
        "section_id": "a1",
        "kind": "award",
        "title": "接棒奖",
        "text": "接得住",
        "subject_member_key": ALICE,
    }
    changes = {
        "personal": {"picks": {ALICE: data["picks"]}, "words": {ALICE: words}},
        "ai_content": {"sections": [award]},
    }
    w.ok("PUT", w.plan_url(plan), json=changes)
    pages = {p["displayName"]: p for p in w.bundle(plan)["personalBundles"]}
    mine = {c["id"]: c for c in pages["爱丽丝"]["cards"]}
    assert mine["personal-overview"]["aiCopy"] == "你又来了。"
    assert mine["personal-vocab"]["rankings"][0]["note"] == "说了就当做了"
    assert pages["爱丽丝"]["epilogue"] == "剧本先欠着，人别走。"
    assert [s["title"] for s in pages["爱丽丝"]["aiSections"]] == ["接棒奖"]
    others = pages["鲍勃"]
    assert others["aiSections"] == [] and not any(c.get("aiCopy") for c in others["cards"])
    assert ALICE not in json.dumps(w.bundle(plan))

    # Names in these words follow the privacy settings like everything else.
    w.ok("PATCH", f"/api/groups/{w.group_id}/members/{BOB}", json={"hide_in_share": True})
    bundle = w.bundle(plan)
    assert "鲍勃" not in json.dumps(bundle["personalBundles"], ensure_ascii=False)
    body = {"kind": "page", "targets": [bob]}
    assert w.client.post(w.generate_url, json=body).status_code >= 400
    w.ok("POST", f"/api/datasets/{w.dataset_id}/plans/{pid}/freeze")
    assert w.error("POST", w.generate_url, json={**body, "targets": [alice]}) == (
        "FROZEN_PLAN_IMMUTABLE"
    )


def test_letters_come_from_the_ai_or_not_at_all(world: World) -> None:
    w = world
    w.enable()
    plan = w.plan()

    def letters() -> Any:
        people = {p["displayName"]: p for p in w.bundle(plan)["personalBundles"]}
        alice = {c["id"]: c for c in people["爱丽丝"]["cards"]}
        return alice.get("personal-behavior-card"), people["爱丽丝"]["mbtiCode"]

    assert letters() == (None, None)
    w.generate("mbti", ALICE)
    note = w.notes("mbti")[ALICE]
    assert note["title"] == "ENFP" and [a["letter"] for a in note["data"]["axes"]] == list("ENFP")
    shown, code = letters()
    assert code == "ENFP" and shown["mbti"]["quip"] and len(shown["mbti"]["axes"]) == 4
    assert "仅供娱乐" in shown["mbti"]["disclaimer"]

    # The reason for a letter does not outlive the letter.
    w.change("mbti", ALICE, title="INFP")
    shown, code = letters()
    assert code == "INFP" and [a["letter"] for a in shown["mbti"]["axes"]] == list("NFP")
    off = {"cards": {"personal-behavior-card": {"blocks": {"letters": {"enabled": False}}}}}
    w.ok("PUT", w.plan_url(plan), json={"personal": off})
    shown, _code = letters()
    assert shown["mbti"]["text"] and shown["mbti"]["axes"] == []

    # Three letters are not a type.
    def _three(phase: str, body: dict[str, Any]) -> Any:
        answer = default(phase, body)
        return {**answer, "axes": answer["axes"][:3]}

    w.llm.override = _three
    job = w.generate("mbti", BOB)
    assert job["batches"][0]["error_code"] == "UNUSABLE_ANSWER"
    w.change("mbti", ALICE, hidden=True)
    assert letters() == (None, None)


def test_a_bad_comment_on_a_page_costs_only_itself(world: World) -> None:
    w = world
    w.enable()

    def _one_wrong(phase: str, body: dict[str, Any]) -> Any:
        answer = default(phase, body)
        first = next(iter(answer["remarks"]))
        answer["remarks"][first] = "说了 98765 遍"
        return answer

    w.llm.override = _one_wrong
    target = f"{w.plan()['plan_id']}|{ALICE}"
    assert w.generate("page", target)["status"] == "SUCCEEDED"
    data = w.notes("page")[target]["data"]
    assert data["quips"] and "98765" not in json.dumps(data)


def test_invented_lines_never_repeat_real_speech(world: World) -> None:
    w = world
    w.enable()

    def _copying(phase: str, body: dict[str, Any]) -> Any:
        answer = default(phase, body)
        speaker = answer["theatre"]["lines"][0]["speaker"]
        lines = ["今晚继续讨论", "星灯社的剧本吗"]  # one real message, cut in two
        answer["theatre"]["lines"] = [{"speaker": speaker, "text": t} for t in lines]
        return answer

    w.llm.override = _copying
    job = w.generate("report", w.plan()["plan_id"], theatre=True)
    assert job["batches"][0]["error_code"] == "UNUSABLE_ANSWER"


# ---- 6. pictures ---------------------------------------------------------------------------


def _all_metrics(w: World) -> Any:
    body = w.ok("GET", f"/api/datasets/{w.dataset_id}/metrics/all")
    return {
        mid: {k: m[k] for k in ("availability", "data", "denominators")}
        for mid, m in body["metrics"].items()
    }


def test_captions_are_deduplicated_and_never_touch_statistics(world: World) -> None:
    w = world
    w.enable()
    url = f"/api/datasets/{w.dataset_id}/ai/images"
    before = _all_metrics(w)
    offered = w.ok("GET", url)
    assert {c["md5"] for c in offered} == set(MD5.values())
    assert all(c["has_local"] and c["caption"] is None for c in offered)

    job = w.generate("image", MD5["a"], MD5["a"].upper(), MD5["b"], MD5["a"])
    assert job["status"] == "SUCCEEDED" and len(w.llm.calls) == 1
    parts = [p for p in w.llm.calls[0]["messages"][1]["content"] if p["type"] == "image_url"]
    assert len(parts) == 2 and all("base64," in p["image_url"]["url"] for p in parts)
    detail = w.ok("GET", f"/api/ai/jobs/{job['job_id']}/requests/{job['batches'][0]['batch_id']}")
    assert [i["data_uri"] for i in detail["images"]] == [p["image_url"]["url"] for p in parts]
    assert all(c["caption"] for c in w.ok("GET", url))
    assert _all_metrics(w) == before

    # Known pictures are not sent again, and foreign ones never.
    body = {"kind": "image", "targets": [MD5["a"]]}
    assert w.error("POST", w.generate_url, json=body) == "AI_INSUFFICIENT_SAMPLE"
    body = {"kind": "image", "targets": ["f" * 32]}
    assert w.error("POST", w.generate_url, json=body) == "NOT_FOUND"

    # Later readings know what the pictures show.
    w.generate("moment", f"evt_{0}_{4_000_000_000_000}")
    assert "[表情包：纯色方块图样" in user_text(w.llm.calls[-1])
    assert w.ok("DELETE", f"/api/groups/{w.group_id}/ai/notes")["removed"] == 3
    assert all(c["caption"] is None for c in w.ok("GET", url))


def test_captions_are_cleaned_when_stored(world: World) -> None:
    w = world
    w.enable()
    w.llm.override = lambda _p, _b: {
        "images": [{"image": "I1", "caption": "爱丽丝的号 23456789", "tag": "P01"}]
    }
    w.generate("image", MD5["a"])
    row = next(
        c for c in w.ok("GET", f"/api/datasets/{w.dataset_id}/ai/images") if c["md5"] == MD5["a"]
    )
    assert "爱丽丝" not in row["caption"] and "23456789" not in row["caption"]


# ---- 7. deleting ---------------------------------------------------------------------------


def _group_rows(db: Path) -> dict[str, int]:
    tables = ("ai_runs", "ai_previews", "ai_job_batches", "ai_notes", "ai_grants", "vlm_captions")
    with sqlite3.connect(db) as conn:
        found = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
        jobs = "SELECT COUNT(*) FROM jobs WHERE job_type LIKE 'ai_%'"
        return {**found, "jobs": conn.execute(jobs).fetchone()[0]}


def test_deleting_import_or_group_removes_all_ai_data(world: World) -> None:
    w = world
    w.enable()
    db = w.data_dir / "qq_chat_report.db"
    w.generate("pair", PAIR)
    w.generate("image", MD5["a"])
    assert all(_group_rows(db).values()), _group_rows(db)
    w.ok("DELETE", f"/api/imports/{w.import_id}")
    left = _group_rows(db)
    assert left.pop("ai_grants") == 1 and not any(left.values()), left

    res = w.ok("POST", "/api/imports", json={"source_path": str(w.root / "export")})
    w.dataset_id = res["dataset"]["dataset_id"]
    w.generate("pair", PAIR)
    w.client.request("DELETE", f"/api/groups/{w.group_id}")
    assert not any(_group_rows(db).values()), _group_rows(db)


def test_notes_do_not_show_up_where_their_messages_are_missing(world: World) -> None:
    w = world
    w.enable()
    w.generate("pair", PAIR)
    with sqlite3.connect(w.data_dir / "qq_chat_report.db") as conn:
        raw = json.loads(conn.execute("SELECT note_json FROM ai_notes").fetchone()[0])
        raw["import_ids"].append("imp_other")
        conn.execute("UPDATE ai_notes SET note_json = ?", (json.dumps(raw),))
    assert w.notes("pair") == {}
    body = {"kind": "pair", "target_id": PAIR, "hidden": True}
    assert w.error("PATCH", w.notes_url, json=body) == "NOT_FOUND"


def test_a_dataset_of_one_period_has_words_of_its_own(world: World) -> None:
    """Text about six weeks never replaces, or turns up as, text about the whole record."""
    w = world
    w.enable()
    whole, first = w.dataset_id, w.events()[0]
    w.llm.override = pair_answer(title="整段时间")
    w.generate("pair", PAIR)
    w.generate("moment", first)

    start, end = 1_767_196_800_000 + 5 * 86_400_000, 1_767_196_800_000 + 45 * 86_400_000 - 1
    body = {"group_id": w.group_id, "name": "六周", "import_ids": [w.import_id]}
    window = {"start_ts_ms": start, "end_ts_ms": end}
    bad = {**body, "start_ts_ms": end, "end_ts_ms": start}
    assert w.error("POST", "/api/datasets", json=bad) == "INVALID_PERIOD"
    part = w.ok("POST", "/api/datasets", json={**body, **window})["dataset_id"]
    history = w.ok("GET", f"/api/datasets/{part}/history")
    # The picker still learns how far the imports reach.
    assert history["first_ts_ms"] < start and history["last_ts_ms"] > end
    assert history["window_excluded_record_count"] > 0

    w.dataset_id = part
    assert w.notes("pair") == {}
    inside = start <= int(first.split("_")[0]) and int(first.split("_")[1]) <= end
    assert (first in w.notes("moment")) == inside
    w.llm.override = pair_answer(title="只看六周")
    w.generate("pair", PAIR)
    assert w.notes("pair")[PAIR]["title"] == "只看六周"
    assert w.change("pair", PAIR, quip="改过")["quip"] == "改过"
    sent = [line for line in user_text(w.llm.calls[-1]).split("\n") if line.startswith("— ")]
    assert sent and all("2026-01-06" <= day[2:12] <= "2026-02-14" for day in sent)

    w.dataset_id = whole
    note = w.notes("pair")[PAIR]
    assert note["title"] == "整段时间" and note["quip"] != "改过"


# ---- 8. drafts of earlier versions ---------------------------------------------------------


def test_old_drafts_move_to_their_pages(world: World) -> None:
    from app.storage.codec import compress_json
    from app.storage.migrations import runner

    w = world
    db = w.data_dir / "qq_chat_report.db"
    a = f"{{{{member:{ALICE}}}}}"

    def part(kind: str, title: str, text: str, **more: Any) -> dict[str, Any]:
        return {"kind": kind, "title": title, "text": text, "status": "passed", **more}

    scope = {"import_ids": [w.import_id], "start_ts_ms": None, "end_ts_ms": None}
    pair = {"target": "pair", "member_a": DAVE, "member_b": ALICE}
    drafts = [
        {
            "mode": "ondemand",
            "scope": {**scope, "options": pair},
            "stats": {"pair.total": {"label": "次数", "text": "12"}},
            "sections": [
                part("insight", "一", f"{a} 找了 {{{{stat:pair.total}}}} 次。"),
                {**part("insight", "二", "没通过"), "status": "blocked"},
            ],
        },
        {
            "mode": "mapreduce",
            "scope": {**scope, "options": {}},
            "sections": [
                part("role", "开场的人", "总起头。", subject_member_key=ALICE),
                part("award", "接棒奖", "接得住。", subject_member_key=ALICE),
                part("meme", "接龙", "依次报数。"),
                part("role", "驳回的", "不要。", subject_member_key=BOB, review="rejected"),
            ],
        },
    ]
    with sqlite3.connect(db) as conn:
        for i, draft in enumerate(drafts):
            conn.execute(
                "INSERT INTO ai_artifacts VALUES (?, ?, 1, ?, ?, ?, '[]', NULL, 0, ?, 5)",
                (f"a{i}", f"l{i}", w.group_id, w.dataset_id, draft["mode"], compress_json(draft)),
            )
        conn.execute("DROP TABLE ai_notes")
        conn.execute("DELETE FROM schema_migrations WHERE version >= '0018'")
    runner.run_migrations(w.client.app.state.container.db)  # type: ignore[attr-defined]
    assert w.notes("pair")[PAIR]["text"] == "爱丽丝 找了 12 次。"
    member = w.notes("member")
    assert set(member) == {ALICE} and member[ALICE]["quip"] == "接棒奖：接得住。"
    assert w.notes("term")["接龙"]["text"] == "依次报数。"
