"""Single-file vs multi-chunk 100% equivalence, security guards, time trust, and media boundary."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from app.config import AppConfig
from app.container import build_container
from app.domain.enums import ExportTimeSource, InteractionScope, TimeConfidence
from app.domain.errors import (
    InvalidSourceError,
    PathTraversalError,
    UnsupportedChatTypeError,
)

from tests.fixtures.qce_factory import (
    make_chat_info,
    make_message,
    make_metadata,
    make_sender,
    write_chunked_export,
    write_single_json_export,
)


def _generate_equivalence_messages() -> list[dict[str, object]]:
    alice = make_sender("u_a", uin="20001", group_card="甲同学", nickname="甲", title="先锋")
    bob = make_sender("u_b", uin="20002", group_card="乙同学", nickname="乙")
    carol = make_sender("u_c", uin="20003", nickname="丙")
    bot1 = make_sender("u_bot1", uin="90001", nickname="机器人一号")
    bot2 = make_sender("u_bot2", uin="90002", nickname="机器人二号")

    base_ts = 1760000000000
    msgs: list[dict[str, object]] = []

    # 1. Cross-chunk reply anchor in chunk 1
    msgs.append(
        make_message(
            "m_001",
            seq="10",
            ts_ms=base_ts + 1000,
            sender=alice,
            elements=[
                {"type": "text", "data": {"text": "跨分片引用起点消息 https://example.com/a"}}
            ],
        )
    )
    # 2. Same-second reversed seq order (seq 12 appears before seq 11 at identical ts_ms)
    msgs.append(
        make_message(
            "m_002_later_seq",
            seq="12",
            ts_ms=base_ts + 2000,
            sender=bob,
            elements=[{"type": "text", "data": {"text": "同秒序号12"}}],
        )
    )
    msgs.append(
        make_message(
            "m_003_earlier_seq",
            seq="11",
            ts_ms=base_ts + 2000,
            sender=alice,
            elements=[{"type": "text", "data": {"text": "同秒序号11"}}],
        )
    )
    # 3. Mixed text + markdown (different content; must prefer text, no double count)
    msgs.append(
        make_message(
            "m_004_mixed_md",
            seq="13",
            ts_ms=base_ts + 3000,
            sender=bot1,
            raw_type="type_31",
            elements=[
                {"type": "text", "data": {"text": "优先文本内容"}},
                {"type": "markdown", "data": {"content": "**完全不同的Markdown内容**"}},
                {"type": "inline_keyboard", "data": {"botAppid": "10203040", "rows": []}},
            ],
        )
    )
    # 4. Pure markdown only (no text element; must count in analyzable_text)
    msgs.append(
        make_message(
            "m_005_pure_md",
            seq="14",
            ts_ms=base_ts + 4000,
            sender=bot2,
            raw_type="type_31",
            elements=[
                {
                    "type": "markdown",
                    "data": {"content": "## 纯Markdown公告 [查看](https://x.test)"},
                },
                {"type": "inline_keyboard", "data": {"botAppid": "10203041", "rows": []}},
            ],
        )
    )
    # 5. All remaining element types (image photo + sticker, face, market_face, video, audio, file,
    #    json, wallet, forward)
    msgs.append(
        make_message(
            "m_006_media",
            seq="15",
            ts_ms=base_ts + 5000,
            sender=carol,
            elements=[
                {
                    "type": "image",
                    "data": {
                        "md5": "AAAA1111",
                        "subType": "sticker",
                        "size": 1024,
                        "width": 128,
                        "height": 128,
                        "localPath": "images/sticker1.png",
                    },
                },
                {
                    "type": "image",
                    "data": {
                        "md5": "BBBB2222",
                        "subType": "photo",
                        "size": 2048,
                        "localPath": "images/photo1.jpg",
                    },
                },
                {"type": "face", "data": {"id": "178", "faceType": 1}},
                {
                    "type": "market_face",
                    "data": {"emojiId": "e1", "emojiPackageId": "p1", "tabName": "经典专辑"},
                },
                {"type": "video", "data": {"duration": 0, "size": 50000}},
                {"type": "audio", "data": {"duration": 12, "size": 8000}},
                {"type": "file", "data": {"filename": "report.pdf", "md5": "f1", "size": 999}},
                {"type": "json", "data": {"appName": "Bilibili", "url": "https://b23.tv/abc"}},
                {"type": "wallet", "data": {"payload": {"kind": "redpacket"}}},
                {"type": "forward", "data": {"messageCount": 3, "messages": []}},
            ],
        )
    )

    # 6. Pad up to 200 messages across 3 chunks including cross-chunk repeat and interactions.
    for i in range(7, 196):
        sender = [alice, bob, carol][i % 3]
        text = "复读测试句" if 65 <= i <= 72 else f"第 {i} 条合成消息 😀"
        msgs.append(
            make_message(
                f"m_{i:03d}",
                seq=str(10 + i),
                ts_ms=base_ts + i * 1000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": text}}],
            )
        )

    # 7. Cross-chunk reply + @ to same target (must deduplicate to 1 edge with via_at & via_reply)
    msgs.append(
        make_message(
            "m_196_cross_reply_and_at",
            seq="210",
            ts_ms=base_ts + 200_000,
            sender=bob,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m_001"}},
                {"type": "at", "data": {"atType": 2, "uid": "u_a", "uin": "20001", "name": "@甲"}},
                {"type": "text", "data": {"text": "同条引用加艾特"}},
            ],
            mentions=[{"type": "user", "uid": "u_a", "name": "甲"}],
        )
    )
    # 8. Human -> Bot interaction
    msgs.append(
        make_message(
            "m_197_human_to_bot",
            seq="211",
            ts_ms=base_ts + 201_000,
            sender=alice,
            elements=[
                {"type": "at", "data": {"atType": 2, "uid": "u_bot1", "uin": "90001"}},
                {"type": "text", "data": {"text": "查一下天气"}},
            ],
        )
    )
    # 9. Bot -> Bot interaction (verifies all = human_only + bot_human + bot_bot!)
    msgs.append(
        make_message(
            "m_198_bot_to_bot",
            seq="212",
            ts_ms=base_ts + 202_000,
            sender=bot1,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m_005_pure_md"}},
                {"type": "text", "data": {"text": "机器人互回"}},
            ],
        )
    )
    # 10. System & recalled messages (excluded from valid_message_count)
    msgs.append(
        make_message(
            "m_199_sys",
            seq="213",
            ts_ms=base_ts + 203_000,
            sender=alice,
            raw_type="system",
            system=True,
            recalled=False,
            elements=[{"type": "system", "data": {"subType": "notice"}}],
        )
    )
    msgs.append(
        make_message(
            "m_200_recalled",
            seq="214",
            ts_ms=base_ts + 204_000,
            sender=bob,
            raw_type="system",
            system=True,
            recalled=True,
            elements=[{"type": "system", "data": {"subType": "recall"}}],
        )
    )
    return msgs


def test_single_json_and_chunked_jsonl_100_percent_equivalent(tmp_path: Path) -> None:
    """Single JSON and 3-chunk JSONL of the same 200 messages produce identical results."""
    msgs = _generate_equivalence_messages()
    resources = {"images/sticker1.png": b"\x89PNG\r\n\x1a\nfake"}

    chunked_dir = write_chunked_export(
        tmp_path / "group_eq_20261221_100000000_chunked_jsonl",
        msgs,
        chunk_count=3,
        resources=resources,
    )
    single_path = write_single_json_export(
        tmp_path / "single" / "group_eq_20261221_100000000.json",
        msgs,
        resources=resources,
    )

    c_chunked = build_container(AppConfig(data_dir=tmp_path / "db_chunked"))
    c_single = build_container(AppConfig(data_dir=tmp_path / "db_single"))

    res_chunked = c_chunked.import_service.import_source(str(chunked_dir))
    res_single = c_single.import_service.import_source(str(single_path))

    assert res_chunked.counts == res_single.counts
    assert res_chunked.counts.input_record_count == 200
    assert res_chunked.counts.parsed_record_count == 200
    assert res_chunked.counts.unique_message_count == 200
    assert res_chunked.counts.valid_message_count == 198
    # m_004 has text+markdown (counted in text & markdown & analyzable), m_005 pure markdown
    assert res_chunked.counts.markdown_elem_message_count == 2
    assert (
        res_chunked.counts.analyzable_text_message_count
        == res_chunked.counts.text_elem_message_count + 1
    )

    view_c = c_chunked.dataset_repo.open_view(res_chunked.dataset.dataset_id)
    view_s = c_single.dataset_repo.open_view(res_single.dataset.dataset_id)

    msgs_c = list(view_c.iter_messages())
    msgs_s = list(view_s.iter_messages())
    assert len(msgs_c) == len(msgs_s) == 200

    # Same-second seq 11 must sort before seq 12 in both!
    assert [str(m.msg_id) for m in msgs_c[:3]] == [
        "m_001",
        "m_003_earlier_seq",
        "m_002_later_seq",
    ]
    for mc, ms in zip(msgs_c, msgs_s, strict=True):
        assert mc.model_dump(exclude={"group_id"}) == ms.model_dump(exclude={"group_id"})

    # Mixed text+markdown must use text only (no double counting)
    m4 = next(m for m in msgs_c if str(m.msg_id) == "m_004_mixed_md")
    assert m4.clean_text == "优先文本内容"
    m5 = next(m for m in msgs_c if str(m.msg_id) == "m_005_pure_md")
    assert "纯Markdown公告" in m5.clean_text

    # Interactions before bot confirmation: all == human_only == 3
    edges_c = list(view_c.iter_interactions(InteractionScope.ALL))
    edges_s = list(view_s.iter_interactions(InteractionScope.ALL))
    assert len(edges_c) == len(edges_s) == 3
    assert [e.model_dump(exclude={"group_id"}) for e in edges_c] == [
        e.model_dump(exclude={"group_id"}) for e in edges_s
    ]
    # Verify deduplicated reply + @ edge carries both flags and exact latency
    cross_edge = next(e for e in edges_c if str(e.msg_id) == "m_196_cross_reply_and_at")
    assert cross_edge.via_at is True
    assert cross_edge.via_reply is True
    assert cross_edge.latency_ms == 199_000

    # Confirm both bots and check four-way partition: all = human_only + bot_human + bot_bot
    for bot_uid in ("uid:u_bot1", "uid:u_bot2"):
        c_chunked.import_service.update_member_governance(
            res_chunked.group.group_id,
            next(m.member_key for m in view_c.list_members() if str(m.member_key) == bot_uid),
            is_bot_confirmed=True,
        )
    summary = c_chunked.import_service.get_dataset_summary(res_chunked.dataset.dataset_id)
    ic = summary.interaction_counts
    assert ic["all"] == 3
    assert ic["human_only"] == 1
    assert ic["bot_human"] == 1
    assert ic["bot_bot"] == 1
    assert ic["all"] == ic["human_only"] + ic["bot_human"] + ic["bot_bot"]

    # Class-A invariance after deleting local resources/ directory
    assert (
        c_chunked.asset_repo.resolve_local_path(res_chunked.group.group_id, "aaaa1111") is not None
    )
    shutil.rmtree(chunked_dir / "resources")
    assert c_chunked.asset_repo.resolve_local_path(res_chunked.group.group_id, "aaaa1111") is None
    assert view_c.get_counts() == res_chunked.counts


def test_malformed_lines_captured_without_aborting_import(tmp_path: Path) -> None:
    """Broken JSON lines and missing-id objects are recorded in diagnostics, valid lines succeed."""
    sender = make_sender("u_1", uin="1", nickname="一")
    valid_msgs = [
        make_message("m_ok_1", seq="1", ts_ms=1760000001000, sender=sender, elements=[]),
        make_message("m_ok_2", seq="2", ts_ms=1760000002000, sender=sender, elements=[]),
    ]
    export_dir = write_chunked_export(
        tmp_path / "export_malformed",
        valid_msgs,
        chunk_count=1,
        malformed_lines={1: ["{broken json", '{"seq":"3","timestamp":123}', "12345"]},
    )
    container = build_container(AppConfig(data_dir=tmp_path / "db"))
    res = container.import_service.import_source(str(export_dir))

    assert res.counts.input_record_count == 5
    assert res.counts.parsed_record_count == 2
    assert res.counts.malformed_record_count == 3
    assert res.counts.unique_message_count == 2
    assert res.import_record.diagnostics_json["malformed_count"] == 3


def test_path_traversal_symlink_and_chat_gate_rejections(tmp_path: Path) -> None:
    """Reject ../ traversal, symlink escapes, private chats, and standalone JSONL/TXT files."""
    container = build_container(AppConfig(data_dir=tmp_path / "db"))

    # 1. Parent traversal in manifest relativePath
    traversal_dir = write_chunked_export(
        tmp_path / "export_traversal",
        [],
        override_chunk_entries=[{"index": 1, "relativePath": "../secret.jsonl"}],
    )
    with pytest.raises(PathTraversalError):
        container.import_service.probe_source(str(traversal_dir))

    # 2. Symlink escape pointing outside export root
    outside_file = tmp_path / "outside.jsonl"
    outside_file.write_text("{}\n", encoding="utf-8")
    symlink_dir = write_chunked_export(tmp_path / "export_symlink", [], chunk_count=1)
    escape_link = symlink_dir / "chunks" / "c000001.jsonl"
    escape_link.unlink()
    os.symlink(outside_file, escape_link)
    with pytest.raises(PathTraversalError):
        container.import_service.probe_source(str(symlink_dir))

    # 3. Private chat rejected
    private_dir = write_chunked_export(
        tmp_path / "export_private",
        [],
        chat_info=make_chat_info(chat_type="private"),
    )
    with pytest.raises(UnsupportedChatTypeError):
        container.import_service.probe_source(str(private_dir))

    # 4. Standalone .jsonl and .txt rejected
    standalone_jsonl = tmp_path / "orphan.jsonl"
    standalone_jsonl.write_text('{"id":"1"}\n', encoding="utf-8")
    with pytest.raises(InvalidSourceError):
        container.import_service.probe_source(str(standalone_jsonl))

    txt_file = tmp_path / "chat.txt"
    txt_file.write_text("hello", encoding="utf-8")
    with pytest.raises(InvalidSourceError):
        container.import_service.probe_source(str(txt_file))


def test_export_time_five_level_confidence(tmp_path: Path) -> None:
    """Verify declared/user_confirmed/dir_name/file_mtime/unknown provenance & trust tiers."""
    container = build_container(AppConfig(data_dir=tmp_path / "db"))

    # 1. Declared in file -> HIGH
    d1 = write_chunked_export(
        tmp_path / "plain_dir_1",
        [],
        metadata=make_metadata({"exportedAt": "2026-12-20T08:00:00+08:00"}),
    )
    p1 = container.import_service.probe_source(str(d1))
    assert p1.export_time.source == ExportTimeSource.DECLARED_IN_FILE
    assert p1.export_time.confidence == TimeConfidence.HIGH

    # 2. User confirmed overrides everything -> HIGH
    p2 = container.import_service.probe_source(str(d1), user_confirmed_export_time_ms=1766000000000)
    assert p2.export_time.source == ExportTimeSource.USER_CONFIRMED
    assert p2.export_time.confidence == TimeConfidence.HIGH
    assert p2.export_time.export_time_ms == 1766000000000

    # 3. Parsed from dir name -> INFERRED
    d3 = write_chunked_export(tmp_path / "group_demo_1001_20261221_180848465_chunked_jsonl", [])
    p3 = container.import_service.probe_source(str(d3))
    assert p3.export_time.source == ExportTimeSource.PARSED_FROM_DIR_NAME
    assert p3.export_time.confidence == TimeConfidence.INFERRED

    # 4. File mtime fallback -> LOW
    d4 = write_chunked_export(tmp_path / "plain_no_ts_dir", [])
    p4 = container.import_service.probe_source(str(d4))
    assert p4.export_time.source == ExportTimeSource.FILE_MTIME
    assert p4.export_time.confidence == TimeConfidence.LOW


@pytest.mark.parametrize("field", ["bytes", "count", "startTsMs", "endTsMs"])
def test_chunk_integrity_mismatch_reported_in_diagnostics(tmp_path: Path, field: str) -> None:
    """Manifest chunk bytes/count/startTsMs/endTsMs discrepancies are surfaced in diagnostics."""
    import json

    sender = make_sender("u_1", group_card="甲")
    export_dir = write_chunked_export(
        tmp_path / f"integrity_{field}",
        [
            make_message(
                "1",
                seq="1",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "hi"}}],
            )
        ],
        chunk_count=1,
    )
    manifest = export_dir / "manifest.json"
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    chunk = doc["chunked"]["chunks"][0]
    chunk[field] += -1 if field == "startTsMs" else 1
    manifest.write_text(json.dumps(doc), encoding="utf-8")

    container = build_container(AppConfig(data_dir=tmp_path / "db"))
    res = container.import_service.import_source(str(export_dir))
    mismatches = res.import_record.diagnostics_json.get("chunk_integrity_mismatches")
    assert isinstance(mismatches, list) and len(mismatches) >= 1
    assert any(m["field"] == field for m in mismatches)


def test_null_peer_zwj_emoji_same_length_hash_and_same_import_md5(tmp_path: Path) -> None:
    """Verify null peerUid rejection, ZWJ emoji, same-length hash, and multi-path MD5."""
    container = build_container(AppConfig(data_dir=tmp_path / "db"))
    sender = make_sender("u_1", group_card="甲")

    # 1. JSON null peerUid must be rejected
    bad_peer = write_single_json_export(
        tmp_path / "null_peer.json",
        [],
        chat_info={**make_chat_info(), "peerUid": None},
    )
    with pytest.raises((InvalidSourceError, UnsupportedChatTypeError)):
        container.import_service.probe_source(str(bad_peer))

    # 2. ZWJ family emoji stays intact as 1 grapheme cluster
    family = "👨‍👩‍👧‍👦"
    emoji_path = write_single_json_export(
        tmp_path / "emoji.json",
        [
            make_message(
                "1",
                seq="1",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": f"传播 {family}"}}],
            )
        ],
    )
    res_emoji = container.import_service.import_source(str(emoji_path))
    stored_emoji = next(
        container.dataset_repo.open_view(res_emoji.dataset.dataset_id).iter_messages()
    )
    assert stored_emoji.emojis == (family,)

    # 3. Same-length content change under same manifest path is NOT a duplicate
    p_chunk = write_chunked_export(
        tmp_path / "same_len",
        [
            make_message(
                "10",
                seq="10",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "one"}}],
            )
        ],
        chunk_count=1,
    )
    imp1 = container.import_service.import_source(str(p_chunk))
    write_chunked_export(
        tmp_path / "same_len",
        [
            make_message(
                "10",
                seq="10",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "two"}}],
            )
        ],
        chunk_count=1,
    )
    imp2 = container.import_service.import_source(str(p_chunk))
    assert imp1.import_record.import_id != imp2.import_record.import_id

    # 4. Same-import same-MD5 backfill when first candidate path is missing and second exists
    md5_hex = "0123456789abcdef0123456789abcdef"
    m_a = make_message(
        "20",
        seq="20",
        ts_ms=1760000001000,
        sender=sender,
        elements=[{"type": "image", "data": {"md5": md5_hex, "localPath": "images/lost.png"}}],
    )
    m_b = make_message(
        "21",
        seq="21",
        ts_ms=1760000002000,
        sender=sender,
        elements=[{"type": "image", "data": {"md5": md5_hex, "localPath": "images/ok.png"}}],
    )
    p_assets = write_chunked_export(
        tmp_path / "same_imp_md5",
        [m_a, m_b],
        resources={"images/ok.png": b"synthetic"},
    )
    res_assets = container.import_service.import_source(str(p_assets))
    resolved = container.asset_repo.resolve_local_path(res_assets.group.group_id, md5_hex)
    assert resolved is not None and resolved.endswith("ok.png")
