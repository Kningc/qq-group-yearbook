"""Recap Studio, Freeze 9-Pin Immutability, Live Privacy Priority, & 4-Format Export tests."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import AppConfig
from app.main import create_app
from fastapi.testclient import TestClient
from PIL import Image

from tests.fixtures.qce_factory import (
    make_chat_info,
    make_message,
    make_sender,
    write_chunked_export,
)

CANARY_REMARK = "CANARY_M3_SECRET_REMARK_8848"
XSS_PAYLOAD = "<script>alert('m3_xss')</script><img src=x onerror=alert(1)>"


def _make_png_bytes(color: tuple[int, int, int], size: tuple[int, int] = (240, 240)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _build_synthetic_export(
    root: Path,
    *,
    span_days: int = 100,
    peer_uid: str = "990003001",
    extra_msg_prefix: str = "m3",
    start_iso: str = "2026-01-01T10:00:00+08:00",
) -> tuple[Path, dict[str, str]]:
    """Generate a rich synthetic group chat with stickers, replies, mentions, bot, & XSS."""
    alice = make_sender(
        "u_alice_m3",
        uin="310001",
        group_card="爱丽丝",
        nickname="AliceNick",
        name=CANARY_REMARK,
        remark=CANARY_REMARK,
        title="首席史官",
    )
    bob = make_sender(
        "u_bob_m3",
        uin="310002",
        group_card="鲍勃",
        nickname="BobNick",
        remark="CANARY_BOB_REMARK",
        title="复读宗师",
    )
    carol = make_sender("u_carol_m3", uin="310003", group_card="卡罗尔", nickname="CarolNick")
    dave = make_sender("u_dave_m3", uin="310004", group_card="戴夫", nickname="DaveNick")
    eve = make_sender("u_eve_m3", uin="310005", group_card="伊芙", nickname="EveNick")
    bot = make_sender("u_bot_m3", uin="310099", group_card="群助手Bot", nickname="HelperBot")

    stickers_raw = {
        "s1": _make_png_bytes((220, 70, 50)),
        "s2": _make_png_bytes((40, 150, 130)),
        "s3": _make_png_bytes((50, 90, 210)),
    }
    md5_map = {k: hashlib.md5(v).hexdigest() for k, v in stickers_raw.items()}
    resources = {f"resources/images/{md5_map[k]}.png": v for k, v in stickers_raw.items()}

    base_dt = datetime.fromisoformat(start_iso).astimezone(UTC)
    msgs: list[dict[str, Any]] = []
    seq = 1

    members = [alice, bob, carol, dave, eve]
    sample_texts = [
        "今天继续讨论星灯社回顾工坊方案，太有意思了",
        "哈哈哈这个表情包真的太经典了，全群都在刷",
        "周末要不要一起复盘一下年度名场面和热词榜单",
        "星灯社的深夜话题永远最热闹，根本停不下来",
        "刚刚那段接龙笑死我了，一定要钉选进阶段回顾",
    ]

    # Spread messages cleanly across `span_days` calendar days (including first and last day)
    day_offsets = sorted({0, max(0, span_days - 1), *range(0, span_days, max(1, span_days // 36))})
    for d_idx, day_off in enumerate(day_offsets):
        day_base = base_dt + timedelta(days=day_off)
        for m_idx in range(6):
            sender = members[(d_idx + m_idx) % len(members)]
            ts_ms = int((day_base + timedelta(minutes=m_idx * 4 + (d_idx % 5))).timestamp() * 1000)
            mid = f"{extra_msg_prefix}_{seq:05d}"

            elems: list[dict[str, Any]] = [
                {
                    "type": "text",
                    "data": {"text": sample_texts[(d_idx + m_idx) % len(sample_texts)]},
                }
            ]
            res_list: list[dict[str, Any]] = []

            # Add replies and @mentions between Alice & Bob and Carol
            if m_idx == 1 and len(msgs) >= 1:
                prev_id = msgs[-1]["id"]
                elems.insert(
                    0,
                    {
                        "type": "reply",
                        "data": {
                            "referencedMessageId": prev_id,
                            "senderName": CANARY_REMARK,
                            "senderUin": "310001",
                            "timestamp": ts_ms // 1000,
                        },
                    },
                )
            if m_idx == 2:
                target = bob if sender is alice else alice
                elems.insert(
                    0,
                    {
                        "type": "at",
                        "data": {
                            "uid": target["uid"],
                            "uin": target["uin"],
                            "name": CANARY_REMARK,
                            "atType": 2,
                        },
                    },
                )
            # Attach real stickers
            if m_idx in (3, 4):
                sk = "s1" if (d_idx + m_idx) % 2 == 0 else ("s2" if d_idx % 3 == 0 else "s3")
                s_md5 = md5_map[sk]
                elems.append(
                    {
                        "type": "image",
                        "data": {
                            "subType": "sticker",
                            "md5": s_md5,
                            "localPath": f"resources/images/{s_md5}.png",
                            "size": len(stickers_raw[sk]),
                            "width": 240,
                            "height": 240,
                        },
                    }
                )
                res_list.append(
                    {
                        "type": "image",
                        "subType": "sticker",
                        "md5": s_md5,
                        "localPath": f"resources/images/{s_md5}.png",
                        "size": len(stickers_raw[sk]),
                    }
                )

            msgs.append(
                make_message(
                    mid,
                    seq=str(seq),
                    ts_ms=ts_ms,
                    sender=sender,
                    elements=elems,
                    resources=res_list,
                )
            )
            seq += 1

    # Add a repeat chain + XSS payload message on day 2
    burst_base = base_dt + timedelta(days=min(2, max(0, span_days - 1)), hours=2)
    for r_idx, sp in enumerate((alice, bob, carol, dave)):
        ts_ms = int((burst_base + timedelta(seconds=r_idx * 12)).timestamp() * 1000)
        msgs.append(
            make_message(
                f"{extra_msg_prefix}_rep_{r_idx}",
                seq=str(seq),
                ts_ms=ts_ms,
                sender=sp,
                elements=[{"type": "text", "data": {"text": "典中典必须入档"}}],
            )
        )
        seq += 1

    # Add XSS injection message (authored by Bob so it remains visible even if Alice is hidden)
    xss_ts = int((burst_base + timedelta(minutes=2)).timestamp() * 1000)
    msgs.append(
        make_message(
            f"{extra_msg_prefix}_xss",
            seq=str(seq),
            ts_ms=xss_ts,
            sender=bob,
            elements=[{"type": "text", "data": {"text": f"安全测试原文：{XSS_PAYLOAD}"}}],
        )
    )
    seq += 1

    # Add bot candidate messages + member interacting with bot
    for b_idx in range(4):
        ts_ms = int((burst_base + timedelta(minutes=5 + b_idx)).timestamp() * 1000)
        bot_mid = f"{extra_msg_prefix}_bot_{b_idx}"
        msgs.append(
            make_message(
                bot_mid,
                seq=str(seq),
                ts_ms=ts_ms,
                sender=bot,
                elements=[
                    {"type": "markdown", "data": {"content": "机器人每日播报"}},
                    {"type": "inline_keyboard", "data": {"botAppid": "998877"}},
                ],
            )
        )
        seq += 1
        msgs.append(
            make_message(
                f"{extra_msg_prefix}_bot_reply_{b_idx}",
                seq=str(seq),
                ts_ms=ts_ms + 5000,
                sender=carol,
                elements=[
                    {
                        "type": "reply",
                        "data": {
                            "referencedMessageId": bot_mid,
                            "senderName": "群助手Bot",
                            "senderUin": "310099",
                            "timestamp": ts_ms // 1000,
                        },
                    },
                    {"type": "text", "data": {"text": "收到机器人播报"}},
                ],
            )
        )
        seq += 1

    out_dir = write_chunked_export(
        root,
        msgs,
        chat_info=make_chat_info(peer_uid=peer_uid, name="星灯社M3合成群"),
        chunk_count=2,
        resources=resources,
    )
    return out_dir, md5_map


def _create_client(tmp_path: Path) -> TestClient:
    app = create_app(AppConfig(data_dir=tmp_path / "app_data"))
    return TestClient(app)


def test_plan_crud_period_adaptation_and_themes(tmp_path: Path) -> None:
    """Verify /api/themes, Plan CRUD, 100-day stage adaptation, and 365-day annual adaptation."""
    client = _create_client(tmp_path)

    # 1. Declarative theme registry
    themes_resp = client.get("/api/themes")
    assert themes_resp.status_code == 200
    themes = themes_resp.json()
    theme_ids = {t["id"] for t in themes}
    assert {"yearbook", "editorial", "neon"}.issubset(theme_ids)
    for t in themes:
        assert len(t["metric_slots"]) >= 10
        assert len(t["group_scenes"]) >= 6
        assert len(t["personal_scenes"]) >= 6
        assert len(t["poster_presets"]) >= 2

    # 2. Import 100-day dataset -> period adaptation MUST choose `stage` & auto-omit annual
    exp_100, _ = _build_synthetic_export(tmp_path / "exp_100", span_days=100)
    imp_res = client.post("/api/imports", json={"source_path": str(exp_100)})
    assert imp_res.status_code == 200
    ds_100 = imp_res.json()["dataset"]["dataset_id"]

    plan_resp = client.post(
        f"/api/datasets/{ds_100}/plans",
        json={"theme_id": "yearbook", "title": "百年stage测试"},
    )
    assert plan_resp.status_code == 200
    plan = plan_resp.json()
    assert plan["period_mode"] == "stage"
    assert plan["status"] == "editing"
    annual_mod = next(m for m in plan["modules"] if m["id"] == "annual-comparison")
    assert annual_mod["auto_omitted"] is True
    assert annual_mod["enabled"] is False

    # Update plan: reorder modules, toggle one off, edit custom copy & AI placeholder
    reordered = list(plan["modules"])
    reordered[0], reordered[1] = reordered[1], reordered[0]
    reordered[2]["note"] = "自定义模块注释"
    reordered[0]["ai_copy"] = "本阶段 {{member:uid:u_alice_m3}} 与 {{member:uid:u_bob_m3}} 非常活跃"

    upd_resp = client.put(
        f"/api/datasets/{ds_100}/plans/{plan['plan_id']}",
        json={
            "title": "星灯社百日回顾",
            "theme_id": "editorial",
            "modules": reordered,
            "epilogue": "百日相伴，继续前行。",
        },
    )
    assert upd_resp.status_code == 200
    updated = upd_resp.json()
    assert updated["title"] == "星灯社百日回顾"
    assert updated["theme_id"] == "editorial"
    assert updated["modules"][0]["id"] == reordered[0]["id"]
    assert updated["plan_version"] == 2
    assert updated["version_pins"]["ai_artifact_version"].startswith("ai-")

    # Delete works
    del_resp = client.delete(f"/api/datasets/{ds_100}/plans/{plan['plan_id']}")
    assert del_resp.status_code == 200 and del_resp.json()["deleted"] is True

    # 3. 365-day dataset -> period adaptation chooses `annual` & enables `annual-comparison`
    exp_365, _ = _build_synthetic_export(
        tmp_path / "exp_365", span_days=365, peer_uid="990003365", extra_msg_prefix="yr"
    )
    imp_365 = client.post("/api/imports", json={"source_path": str(exp_365)}).json()
    ds_365 = imp_365["dataset"]["dataset_id"]
    plan_365 = client.post(f"/api/datasets/{ds_365}/plans", json={}).json()
    assert plan_365["period_mode"] == "annual"
    annual_365 = next(m for m in plan_365["modules"] if m["id"] == "annual-comparison")
    assert annual_365["auto_omitted"] is False
    assert annual_365["enabled"] is True


def test_sync_freeze_9_pin_immutability_and_deleted_source_import(tmp_path: Path) -> None:
    """Verify editing sync, 9-pin freeze immutability across lexicon/bot/import mutations,
    and full readability + badge when source import is deleted."""
    client = _create_client(tmp_path)
    exp1, _ = _build_synthetic_export(tmp_path / "exp1", span_days=100)
    imp1 = client.post("/api/imports", json={"source_path": str(exp1)}).json()
    gid = imp1["group"]["group_id"]
    ds_id = imp1["dataset"]["dataset_id"]
    imp1_id = imp1["import_record"]["import_id"]

    # Create editing plan and sync after adding a lexicon rule
    plan = client.post(f"/api/datasets/{ds_id}/plans", json={"theme_id": "yearbook"}).json()
    pid = plan["plan_id"]
    assert plan["version_pins"]["lexicon_version"] == 1

    client.post(
        f"/api/groups/{gid}/lexicon",
        json={"rule_type": "merge", "source_term": "回顾工坊"},
    )
    synced = client.post(f"/api/datasets/{ds_id}/plans/{pid}/sync").json()
    assert synced["version_pins"]["lexicon_version"] == 2

    # Freeze plan and assert all 9 exact version pins are populated
    frozen = client.post(f"/api/datasets/{ds_id}/plans/{pid}/freeze").json()
    assert frozen["status"] == "frozen"
    assert frozen["frozen_at_ms"] is not None
    pins = frozen["version_pins"]
    expected_pin_keys = {
        "dataset_scope_hash",
        "import_ids",
        "algorithm_version",
        "lexicon_version",
        "bot_roster_version",
        "timezone",
        "filter_preset",
        "ai_artifact_version",
        "theme_plan_version",
    }
    assert set(pins.keys()) == expected_pin_keys
    assert imp1_id in pins["import_ids"]

    # Editing or re-syncing a frozen plan MUST be rejected with 409
    assert (
        client.put(f"/api/datasets/{ds_id}/plans/{pid}", json={"title": "篡改"}).status_code == 409
    )
    assert client.post(f"/api/datasets/{ds_id}/plans/{pid}/sync").status_code == 409

    before_preview = client.get(f"/api/plans/{pid}/preview").json()["bundle"]

    # Mutate group lexicon (exclude a hot word), confirm bot roster, AND add a second import
    client.post(
        f"/api/groups/{gid}/lexicon",
        json={"rule_type": "exclude", "source_term": "星灯社"},
    )
    client.post(
        f"/api/groups/{gid}/bots/confirm",
        json={"confirmations": [{"member_key": "uid:u_bot_m3", "is_bot_confirmed": True}]},
    )
    exp2, _ = _build_synthetic_export(
        tmp_path / "exp2",
        span_days=5,
        extra_msg_prefix="m3_extra",
        start_iso="2026-06-01T10:00:00+08:00",
    )
    imp2 = client.post("/api/imports", json={"source_path": str(exp2)}).json()
    assert imp2["group"]["group_id"] == gid

    # Frozen report stats, rankings, and 9 version pins MUST stay 100% invariant!
    after_preview = client.get(f"/api/plans/{pid}/preview").json()
    assert after_preview["plan"]["version_pins"] == pins
    assert after_preview["bundle"]["cards"] == before_preview["cards"]
    assert after_preview["bundle"]["posterSummary"] == before_preview["posterSummary"]

    # Delete original source import -> frozen plan MUST survive and flag `source_imports_removed`
    del_imp = client.delete(f"/api/imports/{imp1_id}")
    assert del_imp.status_code == 200

    survived_plan = client.get(f"/api/plans/{pid}").json()
    assert survived_plan["status"] == "frozen"
    assert survived_plan["source_imports_removed"] is True

    survived_preview = client.get(f"/api/plans/{pid}/preview").json()["bundle"]
    assert survived_preview["sourceImportsRemoved"] is True
    assert any("原始聊天记录已删除" in w for w in survived_preview["privacyWarnings"])

    # HTML / ZIP / Poster exports STILL work cleanly even after source import removal
    html_res = client.post(f"/api/plans/{pid}/export/html", json={})
    assert html_res.status_code == 200
    assert "原始聊天记录已删除" in html_res.text


def test_live_privacy_override_placeholders_manual_scan_canary_and_xss(tmp_path: Path) -> None:
    """Verify live hide_in_share & custom_display_name override frozen snapshots (incl.
    {{member:key}} placeholders, manual copy scanner, canary zero-leakage, & XSS/CSP)."""
    client = _create_client(tmp_path)
    exp, _ = _build_synthetic_export(tmp_path / "exp_priv", span_days=100)
    imp = client.post("/api/imports", json={"source_path": str(exp)}).json()
    gid = imp["group"]["group_id"]
    ds_id = imp["dataset"]["dataset_id"]

    # Pin the XSS message so it gets quoted in the report
    pin_resp = client.post(
        f"/api/datasets/{ds_id}/pins",
        json={
            "source_type": "highlight",
            "title": "安全验证名场面",
            "summary": "由 {{member:uid:u_alice_m3}} 与 {{member:uid:u_bob_m3}} 共同触发",
            "start_ts_ms": 1767225600000,
            "end_ts_ms": 1767600000000,
            "anchor_msg_id": "m3_xss",
            "msg_ids": ["m3_xss"],
        },
    )
    assert pin_resp.status_code == 200
    pin_id = pin_resp.json()["pin_id"]

    plan = client.post(
        f"/api/datasets/{ds_id}/plans",
        json={"theme_id": "neon", "pinned_ids": [pin_id]},
    ).json()
    pid = plan["plan_id"]

    # Inject {{member:key}} placeholders + manual copy naming Alice, then FREEZE!
    mods = list(plan["modules"])
    mods[0]["ai_copy"] = "本阶段 {{member:uid:u_alice_m3}} 带领 {{member:uid:u_bob_m3}} 活跃讨论。"
    client.put(
        f"/api/datasets/{ds_id}/plans/{pid}",
        json={
            "modules": mods,
            "epilogue": "特别感谢爱丽丝和大家一路同行。",
        },
    )
    frozen = client.post(f"/api/datasets/{ds_id}/plans/{pid}/freeze").json()
    assert frozen["status"] == "frozen"

    # NOW apply live privacy changes AFTER freezing: hide Alice, rename Bob
    client.patch(
        f"/api/groups/{gid}/members/uid:u_alice_m3",
        json={"hide_in_share": True},
    )
    client.patch(
        f"/api/groups/{gid}/members/uid:u_bob_m3",
        json={"custom_display_name": "鲍勃尊享版"},
    )

    preview = client.get(f"/api/plans/{pid}/preview").json()["bundle"]
    serialized_cards_and_personal = json.dumps(
        {
            "cards": preview["cards"],
            "personalBundles": preview["personalBundles"],
            "posterSummary": preview["posterSummary"],
        },
        ensure_ascii=False,
    )

    # 1. Alice disappears from rankings, pairs, personal bundles, and AI placeholders!
    #    (Only user-typed epilogue still mentions her -> caught by manualCopyWarnings!)
    non_epilogue_cards = [c for c in preview["cards"] if c["id"] != "epilogue"]
    non_epilogue_json = json.dumps(
        {
            "cards": non_epilogue_cards,
            "personalBundles": preview["personalBundles"],
            "posterSummary": preview["posterSummary"],
        },
        ensure_ascii=False,
    )
    assert "爱丽丝" not in non_epilogue_json
    assert "AliceNick" not in non_epilogue_json
    assert "首席史官" not in non_epilogue_json
    assert "{{member:" not in serialized_cards_and_personal

    # 2. Bob's live renamed display name takes effect immediately in frozen report!
    assert "鲍勃尊享版" in non_epilogue_json

    # 3. AI placeholder for hidden Alice triggered review flag & anonymized to 成员#NN
    assert any("已隐藏成员" in flag for flag in preview["aiReviewFlags"])
    assert "成员#" in non_epilogue_cards[0]["aiCopy"]

    # 4. Manual epilogue mentioning hidden Alice triggers manualCopyWarnings (without leaking name)
    assert len(preview["manualCopyWarnings"]) >= 1
    assert any("回顾结语" in w for w in preview["manualCopyWarnings"])
    for w in preview["manualCopyWarnings"]:
        assert "爱丽丝" not in w

    # 5. Canary zero-leakage across HTML + ZIP exports: zero remark, zero uid/uin, zero host path
    html_text = client.post(f"/api/plans/{pid}/export/html", json={}).text
    assert "Content-Security-Policy" in html_text
    assert "default-src 'none'" in html_text
    assert CANARY_REMARK not in html_text
    assert "CANARY_BOB_REMARK" not in html_text
    assert "u_alice_m3" not in html_text
    assert "u_bob_m3" not in html_text
    assert "310001" not in html_text
    assert str(tmp_path) not in html_text
    assert "qa.diagnostics" not in html_text
    # XSS must be strictly escaped inside script JSON
    assert "<script>alert('m3_xss')</script>" not in html_text
    assert "\\u003cscript\\u003ealert('m3_xss')\\u003c/script\\u003e" in html_text

    # 6. Personal poster for hidden member MUST be rejected (404)
    hidden_poster = client.post(
        f"/api/plans/{pid}/export/poster",
        json={"scope": "personal", "member_key": "uid:u_alice_m3"},
    )
    assert hidden_poster.status_code == 404


def test_four_exports_sticker_embedding_caps_and_missing_resources(tmp_path: Path) -> None:
    """Verify HTML, ZIP (no traversal, no hidden personal page), Group & Personal PNG posters,
    sticker embed toggle + byte cap, and graceful missing-resources degradation."""
    client = _create_client(tmp_path)
    exp, _md5_map = _build_synthetic_export(tmp_path / "exp_exp", span_days=100)
    imp = client.post("/api/imports", json={"source_path": str(exp)}).json()
    gid = imp["group"]["group_id"]
    ds_id = imp["dataset"]["dataset_id"]

    # Hide Alice before exporting
    client.patch(f"/api/groups/{gid}/members/uid:u_alice_m3", json={"hide_in_share": True})

    # Case A: embed_stickers = False -> ZERO embedded images
    plan_no_img = client.post(
        f"/api/datasets/{ds_id}/plans",
        json={
            "theme_id": "yearbook",
            "privacy_options": {"embed_stickers": False, "enable_personal_views": True},
        },
    ).json()
    pid_no = plan_no_img["plan_id"]
    prev_no = client.get(f"/api/plans/{pid_no}/preview").json()["bundle"]
    assert prev_no["embeddedAssets"] == {}
    assert prev_no["embeddedAssetBytes"] == 0

    zip_no = client.post(f"/api/plans/{pid_no}/export/zip", json={})
    assert zip_no.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_no.content)) as zf:
        names = zf.namelist()
        assert not any(n.startswith("assets/stickers/") for n in names)

    # Case B: embed_stickers = True with strict byte cap
    plan_img = client.post(
        f"/api/datasets/{ds_id}/plans",
        json={
            "theme_id": "editorial",
            "privacy_options": {
                "embed_stickers": True,
                "sticker_max_px": 128,
                "embed_max_total_bytes": 500_000,
                "enable_personal_views": True,
            },
        },
    ).json()
    pid = plan_img["plan_id"]
    prev_img = client.get(f"/api/plans/{pid}/preview").json()
    bundle = prev_img["bundle"]
    assert len(bundle["embeddedAssets"]) >= 1
    assert 0 < bundle["embeddedAssetBytes"] <= 500_000

    # Validate ZIP archive structure, path safety, & hidden-member personal page exclusion
    zip_resp = client.post(f"/api/plans/{pid}/export/zip", json={})
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        names = zf.namelist()
        assert "index.html" in names
        assert "data/bundle.json" in names
        assert "members/index.html" in names
        assert any(n.startswith("assets/stickers/") for n in names)
        for name in names:
            assert ".." not in name.split("/")
            assert not name.startswith("/")
        # Verify hidden Alice has NO personal page in ZIP
        member_pages = [n for n in names if n.startswith("members/p") and n.endswith(".html")]
        assert len(member_pages) == len(bundle["personalBundles"])
        members_idx = zf.read("members/index.html").decode("utf-8")
        assert "爱丽丝" not in members_idx
        assert "鲍勃" in members_idx

    # Validate Group & Personal PNG posters (PNG magic + exact preset dimensions)
    g_poster = client.post(
        f"/api/plans/{pid}/export/poster",
        json={"scope": "group", "preset_id": "group-long", "theme_id": "neon"},
    )
    assert g_poster.status_code == 200
    assert g_poster.content[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(io.BytesIO(g_poster.content)) as im:
        assert im.size == (1080, 1920)

    p_poster = client.post(
        f"/api/plans/{pid}/export/poster",
        json={"scope": "personal", "member_key": "uid:u_bob_m3", "preset_id": "personal-card"},
    )
    assert p_poster.status_code == 200
    assert p_poster.content[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(io.BytesIO(p_poster.content)) as im:
        assert im.size == (1080, 1440)

    # Case C: Delete local resources/ -> graceful degradation, 0 errors, rankings intact
    shutil.rmtree(exp / "resources")
    prev_missing = client.get(f"/api/plans/{pid}/preview").json()["bundle"]
    assert prev_missing["embeddedAssets"] == {}
    assert prev_missing["embeddedAssetBytes"] == 0
    # Sticker ranking card still preserves all ranked stickers with dataUri=None
    emote_card = next(c for c in prev_missing["cards"] if c["id"] == "emotes-stickers")
    assert len(emote_card["stickers"]) >= 1
    assert all(st["dataUri"] is None for st in emote_card["stickers"])

    assert client.post(f"/api/plans/{pid}/export/html", json={}).status_code == 200
    assert client.post(f"/api/plans/{pid}/export/zip", json={}).status_code == 200
    assert (
        client.post(f"/api/plans/{pid}/export/poster", json={"scope": "group"}).status_code == 200
    )


def test_audit_privacy_hardening_and_lifecycle(tmp_path: Path) -> None:
    """Lock down the audit red lines: empty pins, disabled highlights, persisted privacy
    overrides across deleted imports, zero orphan snapshots, stale person_id 404, account/repeat
    scrubbing, scope pin sync, and frozen network API invariance."""
    import sqlite3

    client = _create_client(tmp_path)
    exp, _ = _build_synthetic_export(tmp_path / "exp_audit", span_days=100)
    imp = client.post("/api/imports", json={"source_path": str(exp)}).json()
    gid = imp["group"]["group_id"]
    ds_id = imp["dataset"]["dataset_id"]
    imp_id = imp["import_record"]["import_id"]
    db_path = tmp_path / "app_data" / "qq_chat_report.db"

    # 1. Create plan first, add pin after -> updating pinned_ids reflects immediately
    plan = client.post(f"/api/datasets/{ds_id}/plans", json={}).json()
    pid = plan["plan_id"]
    pin_id = client.post(
        f"/api/datasets/{ds_id}/pins",
        json={
            "source_type": "highlight",
            "title": "给爱丽丝的纪念",
            "summary": "验收摘要",
            "start_ts_ms": 1767225600000,
            "end_ts_ms": 1767600000000,
            "anchor_msg_id": "m3_xss",
            "msg_ids": ["m3_xss"],
        },
    ).json()["pin_id"]
    client.put(f"/api/datasets/{ds_id}/plans/{pid}", json={"pinned_ids": [pin_id]})
    prev_with_pin = client.get(f"/api/plans/{pid}/preview").json()["bundle"]
    assert len(prev_with_pin["pinnedHighlights"]) == 1

    # 2. Empty pinned_ids=[] -> ZERO quotes leaked
    client.put(f"/api/datasets/{ds_id}/plans/{pid}", json={"pinned_ids": []})
    html_empty = client.post(f"/api/plans/{pid}/export/html", json={}).text
    assert "安全测试原文" not in html_empty
    assert "B类诊断" not in html_empty

    # 3. Re-enable pin, then disable events-highlights module -> ZERO quotes leaked
    mods = client.get(f"/api/plans/{pid}").json()["modules"]
    next(m for m in mods if m["id"] == "events-highlights")["enabled"] = False
    client.put(
        f"/api/datasets/{ds_id}/plans/{pid}",
        json={"pinned_ids": [pin_id], "modules": mods},
    )
    assert "安全测试原文" not in client.post(f"/api/plans/{pid}/export/html", json={}).text

    # 4. Re-enable events-highlights, change interaction_scope to human_only, freeze
    next(m for m in mods if m["id"] == "events-highlights")["enabled"] = True
    client.put(
        f"/api/datasets/{ds_id}/plans/{pid}",
        json={
            "modules": mods,
            "privacy_options": {"interaction_scope": "human_only"},
        },
    )
    frozen = client.post(f"/api/datasets/{ds_id}/plans/{pid}/freeze").json()
    assert frozen["version_pins"]["filter_preset"]["interaction_scope"] == "human_only"

    # 5. Stale/hidden explicit person_id MUST return 404 (never fallback to another person)
    alice_pid = next(
        p["personId"]
        for p in client.get(f"/api/plans/{pid}/preview").json()["bundle"]["personalBundles"]
        if p["displayName"] == "爱丽丝"
    )
    client.patch(f"/api/groups/{gid}/members/uid:u_alice_m3", json={"hide_in_share": True})
    assert (
        client.post(
            f"/api/plans/{pid}/export/poster",
            json={"scope": "personal", "person_id": alice_pid},
        ).status_code
        == 404
    )

    # 6. Pin title containing hidden member name triggers warning AND is scrubbed in exports
    prev_hidden = client.get(f"/api/plans/{pid}/preview").json()["bundle"]
    assert prev_hidden["manualCopyWarnings"]
    assert "给爱丽丝的纪念" not in client.post(f"/api/plans/{pid}/export/html", json={}).text

    # 7. Frozen network API stays invariant after post-freeze bot confirmation
    net_before = client.get(f"/api/plans/{pid}/network?layer=merged").json()
    client.post(
        f"/api/groups/{gid}/bots/confirm",
        json={"confirmations": [{"member_key": "uid:u_bot_m3", "is_bot_confirmed": True}]},
    )
    net_after = client.get(f"/api/plans/{pid}/network?layer=merged").json()
    assert [n["member_key"] for n in net_after["nodes"]] == [
        n["member_key"] for n in net_before["nodes"]
    ]
    assert "uid:u_alice_m3" not in {n["member_key"] for n in net_after["nodes"]}

    # 8. Also create an editing draft, then delete source import:
    #    - editing plan & editing snapshot are purged
    #    - frozen plan survives AND Alice stays hidden via member_privacy_overrides!
    draft = client.post(f"/api/datasets/{ds_id}/plans", json={}).json()
    draft_id = draft["plan_id"]
    assert client.delete(f"/api/imports/{imp_id}").status_code == 200
    assert client.post(f"/api/plans/{draft_id}/export/html", json={}).status_code == 404
    after_del_html = client.post(f"/api/plans/{pid}/export/html", json={}).text
    assert "爱丽丝" not in after_del_html

    # 9. Deleting the frozen plan via /api/plans/{plan_id} leaves ZERO orphan snapshots
    assert client.delete(f"/api/plans/{pid}").status_code == 200
    with sqlite3.connect(db_path) as conn:
        snap_count = conn.execute("SELECT count(*) FROM analysis_snapshots").fetchone()[0]
    assert snap_count == 0


def test_retest_identity_accounts_case_clear_subset_sparse_and_delete_choice(
    tmp_path: Path,
) -> None:
    """Lock down the edge cases: account in identity fields, contact surviving delete,
    mixed-case hidden masking, cleared custom name after delete, subset reimport unique personId,
    sparse-group first pin activation, and delete_frozen_plans option."""
    from tests.fixtures.qce_factory import make_chat_info

    acct = "732601958"
    client = _create_client(tmp_path / "case1")
    sender = make_sender(
        "u_edge_1",
        uin=acct,
        group_card=acct,
        nickname="AmberLin",
        title=f"QQ {acct}",
    )
    msg = make_message(
        "q1",
        seq="1",
        ts_ms=1767300000000,
        sender=sender,
        elements=[
            {"type": "text", "data": {"text": f"备用联系方式是 {acct}，客服QQ号：839104265"}}
        ],
    )
    src = write_chunked_export(tmp_path / "case1_in", [msg], chunk_count=1)
    imp = client.post("/api/imports", json={"source_path": str(src)}).json()
    gid = imp["group"]["group_id"]
    ds_id = imp["dataset"]["dataset_id"]
    imp_id = imp["import_record"]["import_id"]

    # Sparse group: create plan with 0 auto events -> add first pin -> update activates module
    plan = client.post(
        f"/api/datasets/{ds_id}/plans",
        json={"epilogue": "本期感谢 amberlin 和 {{member:uid:u_edge_1}}。"},
    ).json()
    pid = plan["plan_id"]
    ev_mod = next(m for m in plan["modules"] if m["id"] == "events-highlights")
    assert ev_mod["auto_omitted"] is True and ev_mod["enabled"] is False

    pin_id = client.post(
        f"/api/datasets/{ds_id}/pins",
        json={
            "source_type": "highlight",
            "title": "首个钉选",
            "summary": "摘要",
            "start_ts_ms": 1767225600000,
            "end_ts_ms": 1767400000000,
            "anchor_msg_id": "q1",
            "msg_ids": ["q1"],
        },
    ).json()["pin_id"]
    updated = client.put(
        f"/api/datasets/{ds_id}/plans/{pid}",
        json={"pinned_ids": [pin_id]},
    ).json()
    ev_after = next(m for m in updated["modules"] if m["id"] == "events-highlights")
    assert ev_after["auto_omitted"] is False and ev_after["enabled"] is True
    assert len(client.get(f"/api/plans/{pid}/preview").json()["bundle"]["pinnedHighlights"]) == 1

    # Set custom_display_name, freeze, then clear custom_display_name & test account-safe fallback
    client.patch(
        f"/api/groups/{gid}/members/uid:u_edge_1", json={"custom_display_name": "早期别名"}
    )
    client.post(f"/api/datasets/{ds_id}/plans/{pid}/sync")
    client.post(f"/api/datasets/{ds_id}/plans/{pid}/freeze")
    client.patch(
        f"/api/groups/{gid}/members/uid:u_edge_1", json={"clear_custom_display_name": True}
    )

    html_before = client.post(f"/api/plans/{pid}/export/html", json={}).text
    assert acct not in html_before
    assert "839104265" not in html_before
    assert "早期别名" not in html_before

    # Delete import -> cleared custom name stays cleared & account stays scrubbed
    assert client.delete(f"/api/imports/{imp_id}").status_code == 200
    html_after = client.post(f"/api/plans/{pid}/export/html", json={}).text
    assert acct not in html_after
    assert "早期别名" not in html_after

    # Mixed-case hidden name masking + custom_display_name containing account
    client2 = _create_client(tmp_path / "case2")
    imp2 = client2.post("/api/imports", json={"source_path": str(src)}).json()
    gid2 = imp2["group"]["group_id"]
    ds2 = imp2["dataset"]["dataset_id"]
    imp2_id = imp2["import_record"]["import_id"]
    p2 = client2.post(
        f"/api/datasets/{ds2}/plans",
        json={"epilogue": "本期感谢 amberlin 的帮助。"},
    ).json()["plan_id"]
    client2.post(f"/api/datasets/{ds2}/plans/{p2}/freeze")
    client2.patch(f"/api/groups/{gid2}/members/uid:u_edge_1", json={"hide_in_share": True})
    html2 = client2.post(f"/api/plans/{p2}/export/html", json={}).text
    assert "amberlin" not in html2.lower()

    # Delete import with delete_frozen_plans=true removes frozen plan too
    assert client2.delete(f"/api/imports/{imp2_id}?delete_frozen_plans=true").status_code == 200
    assert client2.get(f"/api/plans/{p2}").status_code == 404

    # Subset re-import preserves stable unique personIds & distinct posters
    client3 = _create_client(tmp_path / "case3")
    exp3, _ = _build_synthetic_export(tmp_path / "case3_exp", span_days=100)
    imp3 = client3.post("/api/imports", json={"source_path": str(exp3)}).json()
    ds3 = imp3["dataset"]["dataset_id"]
    imp3_id = imp3["import_record"]["import_id"]
    p3 = client3.post(f"/api/datasets/{ds3}/plans", json={}).json()["plan_id"]
    client3.post(f"/api/datasets/{ds3}/plans/{p3}/freeze")
    init_pids = {
        p["displayName"]: p["personId"]
        for p in client3.get(f"/api/plans/{p3}/preview").json()["bundle"]["personalBundles"]
    }
    assert client3.delete(f"/api/imports/{imp3_id}").status_code == 200
    bob_only = write_chunked_export(
        tmp_path / "case3_bob",
        [
            make_message(
                "later_1",
                seq="1",
                ts_ms=1797300000000,
                sender=make_sender("u_bob_m3", uin="310002", group_card="鲍勃"),
                elements=[{"type": "text", "data": {"text": "新阶段消息"}}],
            )
        ],
        chunk_count=1,
        chat_info=make_chat_info(peer_uid="990003001"),
    )
    assert client3.post("/api/imports", json={"source_path": str(bob_only)}).status_code == 200
    cur_pids = {
        p["displayName"]: p["personId"]
        for p in client3.get(f"/api/plans/{p3}/preview").json()["bundle"]["personalBundles"]
    }
    assert cur_pids == init_pids
    pa = client3.post(
        f"/api/plans/{p3}/export/poster",
        json={"scope": "personal", "member_key": "uid:u_alice_m3"},
    )
    pb = client3.post(
        f"/api/plans/{p3}/export/poster",
        json={"scope": "personal", "member_key": "uid:u_bob_m3"},
    )
    assert pa.status_code == pb.status_code == 200
    assert pa.content != pb.content


def test_second_retest_width_variants_single_char_placeholders_unhide_and_zero_residue(
    tmp_path: Path,
) -> None:
    """Lock down all 6 second-retest findings: mixed-case/fullwidth QQ notations, contextual
    single-char hidden member masking, placeholder preservation during quote scrubbing,
    explicit un-hiding surviving import deletion, and zero DB residue on full purge."""
    import sqlite3

    # 1. Mixed-case & fullwidth contact notations + contextual single-char hidden name
    for idx, text in enumerate(
        ("客服Qq号：839104265", "客服ＱＱ号：839104265", "客服QQ号：８３９１０４２６５")
    ):
        c = _create_client(tmp_path / f"fw_{idx}")
        s = make_sender("u_fw", uin="732601958", group_card="岚", nickname="岚")
        m = make_message(
            "m1",
            seq="1",
            ts_ms=1767300000000,
            sender=s,
            elements=[{"type": "text", "data": {"text": text}}],
        )
        src = write_chunked_export(tmp_path / f"fw_in_{idx}", [m], chunk_count=1)
        imp = c.post("/api/imports", json={"source_path": str(src)}).json()
        gid, ds_id = imp["group"]["group_id"], imp["dataset"]["dataset_id"]
        pin = c.post(
            f"/api/datasets/{ds_id}/pins",
            json={
                "source_type": "highlight",
                "title": "联系测试",
                "summary": "摘要",
                "start_ts_ms": 1767225600000,
                "end_ts_ms": 1767400000000,
                "anchor_msg_id": "m1",
                "msg_ids": ["m1"],
            },
        ).json()["pin_id"]
        pid = c.post(
            f"/api/datasets/{ds_id}/plans",
            json={
                "pinned_ids": [pin],
                "epilogue": "感谢群友「岚」本周的帮忙。",
                "privacy_options": {"anonymous_mode": True},
            },
        ).json()["plan_id"]
        c.post(f"/api/datasets/{ds_id}/plans/{pid}/freeze")
        c.patch(f"/api/groups/{gid}/members/uid:u_fw", json={"hide_in_share": True})
        prev = c.get(f"/api/plans/{pid}/preview").json()["bundle"]
        html = c.post(f"/api/plans/{pid}/export/html", json={}).text
        assert text[-9:] not in html
        assert "「岚」" not in html
        assert prev["manualCopyWarnings"]

    # 2. Reply & @ placeholders stay intact across rename/hide/delete (never broken into 未知成员)
    c2 = _create_client(tmp_path / "ph")
    exp2, _ = _build_synthetic_export(tmp_path / "ph_in", span_days=30)
    imp2 = c2.post("/api/imports", json={"source_path": str(exp2)}).json()
    gid2, ds2 = imp2["group"]["group_id"], imp2["dataset"]["dataset_id"]
    p2 = c2.post(f"/api/datasets/{ds2}/plans", json={}).json()["plan_id"]
    pin_r = c2.post(
        f"/api/datasets/{ds2}/pins",
        json={
            "source_type": "highlight",
            "title": "回复 {{member:uid:u_alice_m3}}",
            "summary": "摘要",
            "start_ts_ms": 1767225600000,
            "end_ts_ms": 1767600000000,
            "anchor_msg_id": "m3_00002",
            "msg_ids": ["m3_00002"],
        },
    ).json()["pin_id"]
    c2.put(f"/api/datasets/{ds2}/plans/{p2}", json={"pinned_ids": [pin_r]})
    c2.post(f"/api/datasets/{ds2}/plans/{p2}/freeze")
    c2.patch(f"/api/groups/{gid2}/members/uid:u_alice_m3", json={"custom_display_name": "冬青"})
    hl = c2.get(f"/api/plans/{p2}/preview").json()["bundle"]["pinnedHighlights"][0]
    assert "冬青" in hl["title"]
    assert "冬青" in hl["quotes"][0]["text"]

    # 3. Hide -> Freeze -> Unhide -> Delete import -> stays visible (unhide beats frozen hide)
    c3 = _create_client(tmp_path / "unhide")
    s3 = make_sender("u_uh", uin="732601958", group_card="临时成员", nickname="AmberLin")
    m3 = make_message(
        "m1",
        seq="1",
        ts_ms=1767300000000,
        sender=s3,
        elements=[{"type": "text", "data": {"text": "普通发言"}}],
    )
    src3 = write_chunked_export(tmp_path / "unhide_in", [m3], chunk_count=1)
    imp3 = c3.post("/api/imports", json={"source_path": str(src3)}).json()
    gid3, ds3, imp3_id = (
        imp3["group"]["group_id"],
        imp3["dataset"]["dataset_id"],
        imp3["import_record"]["import_id"],
    )
    c3.patch(f"/api/groups/{gid3}/members/uid:u_uh", json={"hide_in_share": True})
    p3 = c3.post(
        f"/api/datasets/{ds3}/plans", json={"epilogue": "作者 {{member:uid:u_uh}}"}
    ).json()["plan_id"]
    c3.post(f"/api/datasets/{ds3}/plans/{p3}/freeze")
    c3.patch(f"/api/groups/{gid3}/members/uid:u_uh", json={"hide_in_share": False})
    assert c3.delete(f"/api/imports/{imp3_id}").status_code == 200
    after_uh = c3.get(f"/api/plans/{p3}/preview").json()["bundle"]
    assert after_uh["epilogue"] == "作者 临时成员"
    assert len(after_uh["personalBundles"]) == 1

    # 4. Full purge with delete_frozen_plans=true leaves ZERO member_privacy_overrides residue
    c4 = _create_client(tmp_path / "purge")
    imp4 = c4.post("/api/imports", json={"source_path": str(src3)}).json()
    ds4, imp4_id = imp4["dataset"]["dataset_id"], imp4["import_record"]["import_id"]
    p4 = c4.post(f"/api/datasets/{ds4}/plans", json={}).json()["plan_id"]
    c4.post(f"/api/datasets/{ds4}/plans/{p4}/freeze")
    assert c4.delete(f"/api/imports/{imp4_id}?delete_frozen_plans=true").status_code == 200
    db4 = tmp_path / "purge" / "app_data" / "qq_chat_report.db"
    with sqlite3.connect(db4) as conn:
        ov_cnt = conn.execute("SELECT count(*) FROM member_privacy_overrides").fetchone()[0]
    assert ov_cnt == 0

    # 5. Third-retest controls: grouped QQ digits, anon 1-char card preserving 山岚,
    #    and two-step delete (delete import keeping report -> delete last report) leaves 0 overrides
    c5 = _create_client(tmp_path / "ctrl")
    s5 = make_sender("u_c5", uin="732601958", group_card="岚", nickname="岚")
    m5 = make_message(
        "m5",
        seq="1",
        ts_ms=1767300000000,
        sender=s5,
        elements=[
            {
                "type": "text",
                "data": {
                    "text": (
                        "感谢群友「岚」拍下的山岚。"
                        "客服QQ号：839 104 265，备用 732 601 958，"
                        "本月共发送 839 104 265 条消息"
                    )
                },
            }
        ],
    )
    src5 = write_chunked_export(tmp_path / "ctrl_in", [m5], chunk_count=1)
    imp5 = c5.post("/api/imports", json={"source_path": str(src5)}).json()
    ds5, imp5_id = imp5["dataset"]["dataset_id"], imp5["import_record"]["import_id"]
    pin5 = c5.post(
        f"/api/datasets/{ds5}/pins",
        json={
            "source_type": "highlight",
            "title": "对照",
            "summary": "摘要",
            "start_ts_ms": 1767225600000,
            "end_ts_ms": 1767400000000,
            "anchor_msg_id": "m5",
            "msg_ids": ["m5"],
        },
    ).json()["pin_id"]
    p5 = c5.post(
        f"/api/datasets/{ds5}/plans",
        json={
            "pinned_ids": [pin5],
            "epilogue": "感谢群友「岚」拍下的山岚。",
            "privacy_options": {"anonymous_mode": True, "allow_selected_quotes": True},
        },
    ).json()["plan_id"]
    c5.post(f"/api/datasets/{ds5}/plans/{p5}/freeze")
    prev5 = c5.get(f"/api/plans/{p5}/preview").json()["bundle"]
    q5 = prev5["pinnedHighlights"][0]["quotes"][0]["text"]
    assert "「岚」" not in prev5["epilogue"] and "山岚" in prev5["epilogue"]
    assert "「岚」" not in q5 and "山岚" in q5
    assert "732601958" not in q5.replace(" ", "")
    assert "客服QQ号" not in q5
    assert "本月共发送 839 104 265 条消息" in q5

    # Two-step deletion: delete import (keep frozen report), then delete last report -> 0 overrides
    assert c5.delete(f"/api/imports/{imp5_id}").status_code == 200
    assert c5.delete(f"/api/plans/{p5}").status_code == 200
    db5 = tmp_path / "ctrl" / "app_data" / "qq_chat_report.db"
    with sqlite3.connect(db5) as conn:
        ov5 = conn.execute("SELECT count(*) FROM member_privacy_overrides").fetchone()[0]
    assert ov5 == 0


def test_unsaved_choices_preview_then_persist_and_freeze(tmp_path: Path) -> None:
    """Candidates come from the API; a preview stores nothing; a save keeps every choice."""
    client = _create_client(tmp_path)
    exp, _ = _build_synthetic_export(tmp_path / "exp_blocks", span_days=100)
    ds_id = client.post("/api/imports", json={"source_path": str(exp)}).json()["dataset"][
        "dataset_id"
    ]
    plan = client.post(f"/api/datasets/{ds_id}/plans", json={}).json()
    pid = plan["plan_id"]

    group = client.get(f"/api/plans/{pid}/choices").json()
    assert group["outdated"] is False
    cards = {c["card_id"]: {b["id"]: b for b in c["blocks"]} for c in group["cards"]}
    stickers = cards["emotes-stickers"]["stickers"]
    assert stickers["kind"] == "pick" and stickers["candidates"][0]["md5"]
    keep = stickers["candidates"][-1]["key"]

    modules = plan["modules"]
    emotes = next(m for m in modules if m["id"] == "emotes-stickers")
    emotes["blocks"] = {"stickers": {"picks": [keep]}, "lead": {"enabled": False}}
    member = "uid:u_bob_m3"
    mine = client.get(f"/api/plans/{pid}/choices", params={"member_key": member}).json()
    assert next(c["card_id"] for c in mine["cards"]) == "personal-overview"
    personal = {
        "cards": {"personal-rhythm": {"enabled": False}},
        "picks": {member: {"personal-emotes/stickers": []}},
    }
    changes = {"modules": modules, "personal": personal, "show_contents": False}

    def check(bundle: dict[str, Any]) -> None:
        card = next(c for c in bundle["cards"] if c["id"] == "emotes-stickers")
        assert [s["md5"] for s in card["stickers"]] == [keep] and card["summaryText"] == ""
        assert [s["md5"] for s in bundle["posterSummary"]["topStickers"]] == [keep]
        for person in bundle["personalBundles"]:
            assert "personal-rhythm" not in [c["id"] for c in person["cards"]]
        assert member not in json.dumps(bundle)
        assert bundle["showContents"] is False and bundle["showPersonalContents"] is True

    draft = client.post(f"/api/plans/{pid}/preview", json=changes)
    assert draft.status_code == 200
    check(draft.json()["bundle"])
    stored = client.get(f"/api/plans/{pid}").json()
    assert stored["plan_version"] == plan["plan_version"] and stored["personal"]["cards"] == {}

    saved = client.put(f"/api/datasets/{ds_id}/plans/{pid}", json=changes).json()
    assert saved["personal"]["picks"] == personal["picks"]
    synced = client.post(f"/api/datasets/{ds_id}/plans/{pid}/sync").json()
    assert synced["modules"] == saved["modules"] and synced["personal"] == saved["personal"]
    assert client.post(f"/api/datasets/{ds_id}/plans/{pid}/freeze").status_code == 200
    check(client.get(f"/api/plans/{pid}/preview").json()["bundle"])
    assert client.post(f"/api/plans/{pid}/preview", json=changes).status_code == 409
    assert client.post(f"/api/plans/{pid}/export/poster", json={}).content[:4] == b"\x89PNG"

    group_id = plan["group_id"]
    client.patch(f"/api/groups/{group_id}/members/{member}", json={"hide_in_share": True})
    gone = client.get(f"/api/plans/{pid}/choices", params={"member_key": member})
    assert gone.status_code == 404
