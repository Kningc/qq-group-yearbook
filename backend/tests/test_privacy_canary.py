"""Seven-surface privacy canary tests ensuring zero `remark` leakage end-to-end."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import AppConfig
from app.domain.enums import DisplayMode
from app.domain.ids import MemberKey
from app.governance.identity import IdentityPresenter
from app.main import create_app
from app.storage.codec import decompress_message
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export

CANARY_PREFIX = "CANARY_REMARK_999"


def _build_seven_surface_canary_export(export_dir: Path) -> Path:
    sender_a = make_sender(
        "u_alice",
        uin="10001",
        group_card="群名片甲",
        nickname="昵称甲",
        name=f"{CANARY_PREFIX}_SENDER_NAME_A",
        remark=f"{CANARY_PREFIX}_SENDER_REMARK_A",
        title="头衔甲",
    )
    sender_b = make_sender(
        "u_bob",
        uin="10002",
        group_card=None,
        nickname="昵称乙",
        name=f"{CANARY_PREFIX}_SENDER_NAME_B",
        remark=f"{CANARY_PREFIX}_SENDER_REMARK_B",
    )
    sender_c = make_sender(
        "u_charlie",
        uin="10003",
        group_card=None,
        nickname=None,
        name=f"{CANARY_PREFIX}_SENDER_NAME_C",
        remark=f"{CANARY_PREFIX}_SENDER_REMARK_C",
    )

    messages = [
        # Surface 1 & 2: sender.remark & sender.name
        make_message(
            "m_1",
            seq="1",
            ts_ms=1760000001000,
            sender=sender_a,
            elements=[{"type": "text", "data": {"text": "大家好，今天开会"}}],
            fallback_text=f"{CANARY_PREFIX}_FALLBACK_TEXT",
        ),
        # Surface 3, 4, 5: reply.data.senderName, at.data.name, mentions[].name
        make_message(
            "m_2",
            seq="2",
            ts_ms=1760000005000,
            sender=sender_b,
            raw_type="reply",
            elements=[
                {
                    "type": "reply",
                    "data": {
                        "referencedMessageId": "m_1",
                        "messageId": "m_1",
                        "senderName": f"{CANARY_PREFIX}_REPLY_SENDER_NAME",
                        "senderUin": "10001",
                        "content": f"{CANARY_PREFIX}_REPLY_PREVIEW",
                        "previewElements": [{"text": f"{CANARY_PREFIX}_REPLY_PREVIEW_ELEM"}],
                        "timestamp": 1760000001,
                    },
                },
                {
                    "type": "at",
                    "data": {
                        "atType": 2,
                        "uid": "u_alice",
                        "uin": "10001",
                        "name": f"@{CANARY_PREFIX}_AT_NAME",
                    },
                },
                {"type": "text", "data": {"text": "收到！"}},
            ],
            mentions=[
                {
                    "type": "user",
                    "uid": "u_alice",
                    "name": f"{CANARY_PREFIX}_MENTION_NAME",
                }
            ],
            fallback_text=f"@{CANARY_PREFIX}_CONTENT_TEXT_AT 收到！",
        ),
        # Surface 6: forward inner messages and inner sender names
        make_message(
            "m_3",
            seq="3",
            ts_ms=1760000010000,
            sender=sender_c,
            raw_type="forward",
            elements=[
                {
                    "type": "forward",
                    "data": {
                        "title": "聊天记录",
                        "messageCount": 2,
                        "messages": [
                            {
                                "sender": {"name": f"{CANARY_PREFIX}_FORWARD_INNER_SENDER"},
                                "content": {"text": f"{CANARY_PREFIX}_FORWARD_INNER_TEXT"},
                            }
                        ],
                    },
                }
            ],
        ),
        # Surface 7: system & recalled message containing remark in raw system text
        make_message(
            "m_4",
            seq="4",
            ts_ms=1760000015000,
            sender=sender_a,
            raw_type="system",
            system=True,
            recalled=True,
            elements=[
                {
                    "type": "system",
                    "data": {
                        "subType": "recall",
                        "text": f"{CANARY_PREFIX}_SYSTEM_RECALL_TEXT 撤回了一条消息",
                        "summary": f"{CANARY_PREFIX}_SYSTEM_SUMMARY",
                    },
                }
            ],
        ),
        # Dangling reply referencing a non-existent message with remark in senderName
        make_message(
            "m_5",
            seq="5",
            ts_ms=1760000020000,
            sender=sender_b,
            raw_type="reply",
            elements=[
                {
                    "type": "reply",
                    "data": {
                        "referencedMessageId": "m_missing_999",
                        "senderName": f"{CANARY_PREFIX}_DANGLING_REPLY_REMARK",
                    },
                },
                {"type": "text", "data": {"text": "翻到一条旧消息"}},
            ],
        ),
    ]
    return write_chunked_export(export_dir, messages, chunk_count=2)


def test_seven_surface_canary_zero_residue_in_db_and_api(tmp_path: Path) -> None:
    """Zero CANARY_REMARK_999 strings may survive anywhere in SQLite, DatasetView, or HTTP API."""
    export_dir = _build_seven_surface_canary_export(tmp_path / "export_canary")
    app = create_app(AppConfig(data_dir=tmp_path / "data"))
    client = TestClient(app)

    resp = client.post("/api/imports", json={"source_path": str(export_dir)})
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    group_id = payload["group"]["group_id"]
    dataset_id = payload["dataset"]["dataset_id"]

    # 1. Inspect raw SQLite file bytes AND decompressed Zstd variant blobs!
    db_path = tmp_path / "data" / "qq_chat_report.db"
    raw_db_bytes = db_path.read_bytes()
    assert CANARY_PREFIX.encode("utf-8") not in raw_db_bytes

    container = app.state.container
    with container.db.read_connection() as conn:
        for row in conn.execute("SELECT normalized_payload_zstd FROM message_variants").fetchall():
            msg = decompress_message(bytes(row["normalized_payload_zstd"]))
            assert CANARY_PREFIX not in msg.model_dump_json()

        for table in (
            "groups",
            "imports",
            "messages",
            "message_sources",
            "message_elements",
            "interactions",
            "members",
            "member_observations",
            "jobs",
        ):
            for row in conn.execute(f"SELECT * FROM {table}").fetchall():
                assert CANARY_PREFIX not in json.dumps(dict(row), ensure_ascii=False)

    # 2. Check all HTTP endpoints across WORKBENCH, SHARE, and AI modes.
    for mode in ("WORKBENCH", "SHARE", "AI"):
        s_resp = client.get(f"/api/datasets/{dataset_id}/summary", params={"mode": mode})
        assert s_resp.status_code == 200
        assert CANARY_PREFIX not in s_resp.text

        m_resp = client.get(f"/api/datasets/{dataset_id}/messages", params={"mode": mode})
        assert m_resp.status_code == 200
        assert CANARY_PREFIX not in m_resp.text

    # 3. Verify display name priority: custom > groupCard > nickname > anonymous
    summary_wb = client.get(f"/api/datasets/{dataset_id}/summary").json()
    by_key = {m["member_key"]: m["display_name"] for m in summary_wb["members"]}
    assert by_key["uid:u_alice"] == "群名片甲"
    assert by_key["uid:u_bob"] == "昵称乙"
    assert by_key["uid:u_charlie"].startswith("成员#")

    # Apply custom display name & hide_in_share via PATCH API
    patch_resp = client.patch(
        f"/api/groups/{group_id}/members/uid:u_alice",
        json={"custom_display_name": "自定义甲", "hide_in_share": True},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["display_name"] == "自定义甲"

    # In WORKBENCH mode custom name shows; in SHARE mode hidden member degrades to anonymous!
    wb_msgs = client.get(
        f"/api/datasets/{dataset_id}/messages", params={"mode": "WORKBENCH"}
    ).json()["items"]
    assert wb_msgs[0]["sender_display_name"] == "自定义甲"
    assert "@自定义甲" in wb_msgs[1]["rendered_text"]
    assert "[回复 自定义甲]" in wb_msgs[1]["rendered_text"]
    assert wb_msgs[3]["rendered_text"] == "自定义甲 撤回了一条消息"

    share_msgs = client.get(
        f"/api/datasets/{dataset_id}/messages", params={"mode": "SHARE"}
    ).json()["items"]
    assert share_msgs[0]["sender_display_name"].startswith("成员#")
    assert "自定义甲" not in share_msgs[1]["rendered_text"]
    assert "[回复 未知成员]" in share_msgs[4]["rendered_text"]

    # AI mode uses stable P01..Pnn pseudonyms
    members = container.member_repo.list_members(group_id)
    presenter = IdentityPresenter(members)
    assert str(presenter.resolve(MemberKey("uid:u_alice"), DisplayMode.AI)).startswith("P")
    assert str(presenter.resolve(MemberKey("uid:missing"), DisplayMode.AI)) == "未知成员"


def test_corrupted_json_probe_and_system_text_element_never_leak_remark(tmp_path: Path) -> None:
    """Syntax error HTTP 422 and system/recalled text elements must have zero canary residue."""
    broken_json = tmp_path / "broken_canary.json"
    broken_json.write_text(
        '{"chatInfo":{"type":"group","peerUid":"1"},"messages":[{"sender":{"remark":"'
        + CANARY_PREFIX
        + '_SYNTAX_LEAK"},!}]}',
        encoding="utf-8",
    )
    app = create_app(AppConfig(data_dir=tmp_path / "data_err"))
    with TestClient(app) as client:
        resp = client.post("/api/imports/probe", json={"source_path": str(broken_json)})
        assert resp.status_code == 422
        assert CANARY_PREFIX not in resp.text

    # System/recalled message carrying remark inside a `text` element
    sys_sender = make_sender("u_sys", uin="99999", group_card="系统甲", remark=CANARY_PREFIX)
    sys_msg = make_message(
        "m_sys_text",
        seq="1",
        ts_ms=1760000001000,
        sender=sys_sender,
        raw_type="system",
        system=True,
        recalled=True,
        elements=[{"type": "text", "data": {"text": f"{CANARY_PREFIX}_SYS_TEXT 撤回了一条消息"}}],
    )
    export_dir = write_chunked_export(tmp_path / "sys_text_export", [sys_msg], chunk_count=1)
    container = app.state.container
    res = container.import_service.import_source(str(export_dir))
    stored = next(container.dataset_repo.open_view(res.dataset.dataset_id).iter_messages())
    assert CANARY_PREFIX not in stored.model_dump_json()
