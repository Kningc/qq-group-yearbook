"""Tests for M1 L1 metrics, DAG isolation, 6-state availability, 4-way interactions, & HTML."""

from __future__ import annotations

import shutil
from pathlib import Path

from app.config import AppConfig
from app.container import build_container
from app.domain.enums import AvailabilityStatus, ComputeStatus, InteractionScope
from app.domain.ids import MemberKey
from app.governance.bot_detector import detect_bot_candidate
from app.main import create_app
from app.measure.context import MeasureFilter
from app.measure.ranking import RankCandidate, rank_candidates
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import (
    make_chat_info,
    make_message,
    make_sender,
    write_chunked_export,
)


def test_deterministic_competition_ranking_and_cutoff_tie() -> None:
    """Verify primary desc -> first_ts_ms asc -> canonical_key asc and competition ranks 1,2,2,4."""
    cands = [
        RankCandidate(canonical_key="md5_z", primary_value=2.0, first_ts_ms=200, payload="z"),
        RankCandidate(canonical_key="md5_b", primary_value=2.0, first_ts_ms=100, payload="b"),
        RankCandidate(canonical_key="md5_a", primary_value=2.0, first_ts_ms=100, payload="a"),
        RankCandidate(canonical_key="md5_top", primary_value=5.0, first_ts_ms=500, payload="top"),
        RankCandidate(canonical_key="md5_low", primary_value=1.0, first_ts_ms=50, payload="low"),
    ]
    full = rank_candidates(cands)
    assert [i.canonical_key for i in full.items] == [
        "md5_top",
        "md5_a",
        "md5_b",
        "md5_z",
        "md5_low",
    ]
    assert [i.rank for i in full.items] == [1, 2, 2, 2, 5]
    assert [i.is_tied for i in full.items] == [False, True, True, True, False]
    assert full.has_cutoff_tie is False

    top3 = rank_candidates(cands, top_n=3)
    assert [i.canonical_key for i in top3.items] == ["md5_top", "md5_a", "md5_b"]
    assert top3.has_cutoff_tie is True


def test_bot_detector_signals_reasons_and_no_auto_confirm() -> None:
    """Bot detector flags inline_keyboard, markdown ratio, and safe names without auto-confirm."""
    a1 = detect_bot_candidate(
        raw_signals={"inline_keyboard:botAppid:42"},
        total_messages=2,
        markdown_messages=0,
        group_card="普通成员",
    )
    assert a1.is_bot_candidate is True
    assert any("botAppid=42" in r for r in a1.reasons)

    a2 = detect_bot_candidate(
        raw_signals=set(),
        total_messages=10,
        markdown_messages=2,
        group_card="路人甲",
    )
    assert a2.is_bot_candidate is True
    assert any("Markdown" in r for r in a2.reasons)

    a3 = detect_bot_candidate(
        raw_signals=set(),
        total_messages=10,
        markdown_messages=0,
        group_card="群管家小助手",
    )
    assert a3.is_bot_candidate is True
    assert any("命名特征" in r for r in a3.reasons)

    human = detect_bot_candidate(
        raw_signals=set(),
        total_messages=20,
        markdown_messages=0,
        group_card="正常群友",
        nickname="小明",
    )
    assert human.is_bot_candidate is False


def test_four_way_interactions_two_bots_and_precise_cache_invalidation(tmp_path: Path) -> None:
    """Verify all = human_only + bot_human + bot_bot and exact DAG cache invalidation matrix."""
    h1 = make_sender("u_h1", uin="1001", group_card="人类甲", title="首席元老")
    h2 = make_sender("u_h2", uin="1002", group_card="人类乙")
    b1 = make_sender("u_b1", uin="9001", group_card="助手Bot1")
    b2 = make_sender("u_b2", uin="9002", group_card="助手Bot2")

    raw_msgs = [
        # m1: h1 posts
        make_message(
            "m1",
            seq="1",
            ts_ms=1760000001000,
            sender=h1,
            elements=[{"type": "text", "data": {"text": "大家好"}}],
        ),
        # m2: h2 replies to h1 AND @h1 in same message -> deduplicated 1 human_only edge
        make_message(
            "m2",
            seq="2",
            ts_ms=1760000006000,
            sender=h2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m1"}},
                {"type": "at", "data": {"atType": 2, "uid": "u_h1", "uin": "1001"}},
                {"type": "text", "data": {"text": "收到！"}},
            ],
        ),
        # m3: b1 sends inline_keyboard & @h1 -> 1 bot_human edge
        make_message(
            "m3",
            seq="3",
            ts_ms=1760000010000,
            sender=b1,
            elements=[
                {"type": "at", "data": {"atType": 2, "uid": "u_h1", "uin": "1001"}},
                {"type": "inline_keyboard", "data": {"botAppid": "777"}},
                {"type": "markdown", "data": {"content": "**播报**"}},
            ],
        ),
        # m4: h2 replies to b1 -> 1 bot_human edge
        make_message(
            "m4",
            seq="4",
            ts_ms=1760000015000,
            sender=h2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m3"}},
                {"type": "text", "data": {"text": "谢谢机器人"}},
            ],
        ),
        # m5: b2 replies to b1 -> 1 bot_bot edge
        make_message(
            "m5",
            seq="5",
            ts_ms=1760000020000,
            sender=b2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m3"}},
                {"type": "inline_keyboard", "data": {"botAppid": "888"}},
                {"type": "text", "data": {"text": "同步完成"}},
            ],
        ),
        # m6: video with duration=0 (MISSING_FIELD) and 1 audio (INSUFFICIENT_SAMPLE)
        make_message(
            "m6",
            seq="6",
            ts_ms=1760000025000,
            sender=h1,
            elements=[
                {"type": "video", "data": {"duration": 0, "size": 1024}},
                {"type": "audio", "data": {"duration": 3, "size": 512}},
            ],
        ),
    ]

    export_dir = write_chunked_export(tmp_path / "bot_exp", raw_msgs)
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    res = c.import_service.import_source(str(export_dir))
    ds_id = res.dataset.dataset_id
    gid = res.group.group_id

    # Before confirming bots: both candidates detected, but human_only == all == 4!
    members = c.import_service.list_group_members(gid)
    by_key = {str(m.member_key): m for m in members}
    assert by_key["uid:u_b1"].is_bot_candidate is True
    assert by_key["uid:u_b1"].is_bot_confirmed is False
    assert by_key["uid:u_b2"].is_bot_candidate is True
    assert by_key["uid:u_b2"].is_bot_confirmed is False

    ev1, _ = c.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    social_before = ev1["social.interactions"].result.data
    assert social_before is not None
    assert social_before["partition"] == {"all": 4, "human_only": 4, "bot_human": 0, "bot_bot": 0}
    assert social_before["reconciliation_ok"] is True

    # Verify 6-state availability examples
    assert ev1["media.overview"].result.data is not None
    assert ev1["media.overview"].result.data["video"]["duration_availability"] == "MISSING_FIELD"
    assert ev1["media.overview"].result.data["audio"]["availability"] == "INSUFFICIENT_SAMPLE"
    assert ev1["rec.records"].result.data is not None
    assert ev1["rec.records"].result.data["same_millisecond"]["availability"] == "NOT_APPLICABLE"
    assert ev1["msg.latency"].result.availability == AvailabilityStatus.INSUFFICIENT_SAMPLE
    assert ev1["msg.latency"].compute_status == ComputeStatus.SUCCEEDED

    # Class-B metric returns NOT_COMPUTED when asset_resolver is omitted
    ev_no_assets, _ = c.workbench_service.evaluate_metrics(
        ds_id, metric_ids=["qa.local_assets"], include_local_assets=False
    )
    assert ev_no_assets["qa.local_assets"].result.availability == AvailabilityStatus.NOT_COMPUTED

    # Second run -> 100% cache HIT on Class-A metrics
    ev2, _ = c.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert ev2["group.overview"].cache_hit is True
    assert ev2["social.interactions"].cache_hit is True

    # Identity change (custom display name + hide_in_share) -> ZERO cache invalidation!
    c.import_service.update_member_governance(
        gid, MemberKey("uid:u_h1"), custom_display_name="自定义甲", hide_in_share=True
    )
    ev3, member_map = c.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert ev3["group.overview"].cache_hit is True
    assert ev3["social.interactions"].cache_hit is True
    assert str(member_map["uid:u_h1"].display_name) == "自定义甲"

    # Confirm bots -> invalidates social/person/latency, keeps group.overview & time.rhythm HIT!
    _, invalidated = c.workbench_service.confirm_bots(
        gid,
        {MemberKey("uid:u_b1"): True, MemberKey("uid:u_b2"): True},
    )
    assert invalidated >= 1

    ev4, _ = c.workbench_service.evaluate_metrics(
        ds_id,
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert ev4["group.overview"].cache_hit is True
    assert ev4["time.rhythm"].cache_hit is True
    assert ev4["media.overview"].cache_hit is True
    assert ev4["social.interactions"].cache_hit is False

    social_after = ev4["social.interactions"].result.data
    assert social_after is not None
    assert social_after["partition"] == {"all": 4, "human_only": 1, "bot_human": 2, "bot_bot": 1}
    assert social_after["reconciliation_ok"] is True
    assert social_after["total_edges"] == 1  # human_only active scope


def test_cross_window_reply_four_rules(tmp_path: Path) -> None:
    """Verify all 4 cross-window reply rules including single-import non-borrowing."""
    h1 = make_sender("u_cw1", uin="11", group_card="跨窗甲")
    h2 = make_sender("u_cw2", uin="12", group_card="跨窗乙")
    bot = make_sender("u_cw_bot", uin="13", group_card="跨窗Bot")

    # Import A has day-1 anchor (m_day1), bot msg (m_bot), and day-2 replies:
    # - r_in_ds: replies to m_day1 (in Dataset A, outside day-2 window) -> cross_window=True!
    # - r_from_b: replies to m_only_in_b (only exists in Import B) -> MUST NOT borrow from B!
    # - r_missing: replies to non-existent m_gone -> unresolved!
    # - r_bot: replies to m_bot -> excluded when scope=human_only!
    t_day1 = 1760000000000
    t_day2 = t_day1 + 90_000_000  # > 24h later (still tracked as cross_window!)
    t_day2_fast = t_day1 + 5_000  # 5s later (inside window starting at t_day1 + 2000)

    dir_a = write_chunked_export(
        tmp_path / "cw_a",
        [
            make_message(
                "m_day1",
                seq="1",
                ts_ms=t_day1,
                sender=h1,
                elements=[{"type": "text", "data": {"text": "早期消息"}}],
            ),
            make_message(
                "m_bot",
                seq="2",
                ts_ms=t_day1 + 1000,
                sender=bot,
                elements=[
                    {"type": "inline_keyboard", "data": {"botAppid": "1"}},
                    {"type": "text", "data": {"text": "机器人消息"}},
                ],
            ),
            make_message(
                "r_in_ds",
                seq="3",
                ts_ms=t_day2_fast,
                sender=h2,
                elements=[
                    {"type": "reply", "data": {"referencedMessageId": "m_day1"}},
                    {"type": "text", "data": {"text": "跨筛选窗引用"}},
                ],
            ),
            make_message(
                "r_from_b",
                seq="4",
                ts_ms=t_day2_fast + 1000,
                sender=h2,
                elements=[
                    {"type": "reply", "data": {"referencedMessageId": "m_only_in_b"}},
                    {"type": "text", "data": {"text": "引用仅在B里的消息"}},
                ],
            ),
            make_message(
                "r_missing",
                seq="5",
                ts_ms=t_day2_fast + 2000,
                sender=h2,
                elements=[
                    {"type": "reply", "data": {"referencedMessageId": "m_gone"}},
                    {"type": "text", "data": {"text": "引用不存在的消息"}},
                ],
            ),
            make_message(
                "r_bot",
                seq="6",
                ts_ms=t_day2,
                sender=h2,
                elements=[
                    {"type": "reply", "data": {"referencedMessageId": "m_bot"}},
                    {"type": "text", "data": {"text": "回复机器人"}},
                ],
            ),
        ],
    )
    dir_b = write_chunked_export(
        tmp_path / "cw_b",
        [
            make_message(
                "m_only_in_b",
                seq="100",
                ts_ms=t_day1 + 500,
                sender=h1,
                elements=[{"type": "text", "data": {"text": "仅在导入B中"}}],
            ),
        ],
    )

    c = build_container(AppConfig(data_dir=tmp_path / "cw_db"))
    res_a = c.import_service.import_source(str(dir_a), dataset_name="OnlyA")
    _ = c.import_service.import_source(str(dir_b), dataset_name="OnlyB")
    c.workbench_service.confirm_bots(res_a.group.group_id, {MemberKey("uid:u_cw_bot"): True})

    # Window starts at t_day1 + 2000 (excludes m_day1 and m_bot, includes all 4 reply messages)
    win_filter_all = MeasureFilter(
        start_ts_ms=t_day1 + 2000,
        interaction_scope=InteractionScope.ALL,
    )
    ev_all, _ = c.workbench_service.evaluate_metrics(
        res_a.dataset.dataset_id, filters=win_filter_all
    )
    social_all = ev_all["social.interactions"].result.data
    qa_all = ev_all["qa.diagnostics"].result.data
    lat_all = ev_all["msg.latency"].result.data
    assert social_all is not None and qa_all is not None and lat_all is not None

    # Rule 1 & 2 & 3: r_in_ds + r_bot resolved (both cross_window); r_from_b & r_missing unresolved!
    assert social_all["total_edges"] == 2
    assert social_all["cross_window_reply_count"] == 2
    assert qa_all["unresolved_reply_count"] == 2  # r_from_b NOT borrowed from Import B!
    assert lat_all["cross_window_count"] == 2
    assert lat_all["sample_count"] == 1  # r_in_ds (5000ms); r_bot (>24h) is necro
    assert lat_all["necro_reply_count"] == 1
    assert lat_all["median_ms"] == 5000.0

    # Rule 4: under human_only, r_bot is excluded leaving only r_in_ds!
    win_filter_human = MeasureFilter(
        start_ts_ms=t_day1 + 2000,
        interaction_scope=InteractionScope.HUMAN_ONLY,
    )
    ev_h, _ = c.workbench_service.evaluate_metrics(
        res_a.dataset.dataset_id, filters=win_filter_human
    )
    social_h = ev_h["social.interactions"].result.data
    assert social_h is not None
    assert social_h["total_edges"] == 1


def test_delete_resources_zero_diff_class_a_and_zero_class_b_plus_backfill(tmp_path: Path) -> None:
    """Deleting resources/ leaves Class-A metrics identical while Class-B drops to 0."""
    s1 = make_sender("u_m1", uin="501", group_card="贴纸王")
    raw_msgs = [
        make_message(
            "im1",
            seq="1",
            ts_ms=1760000001000,
            sender=s1,
            elements=[
                {
                    "type": "image",
                    "data": {
                        "md5": "aaaa1111",
                        "subType": "sticker",
                        "localPath": "resources/images/st1.png",
                    },
                }
            ],
        ),
        make_message(
            "im2",
            seq="2",
            ts_ms=1760000002000,
            sender=s1,
            elements=[
                {
                    "type": "image",
                    "data": {
                        "md5": "aaaa1111",
                        "subType": "sticker",
                        "localPath": "resources/images/missing_dup.png",
                    },
                }
            ],
        ),
        make_message(
            "im3",
            seq="3",
            ts_ms=1760000003000,
            sender=s1,
            elements=[
                {
                    "type": "image",
                    "data": {
                        "md5": "bbbb2222",
                        "subType": "sticker",
                        "localPath": "resources/images/not_there.png",
                    },
                }
            ],
        ),
    ]
    exp_dir = write_chunked_export(
        tmp_path / "res_exp",
        raw_msgs,
        resources={"images/st1.png": b"\x89PNG\r\n\x1a\nsticker_bytes"},
    )

    c = build_container(AppConfig(data_dir=tmp_path / "res_db"))
    res = c.import_service.import_source(str(exp_dir))
    ds_id = res.dataset.dataset_id

    before, _ = c.workbench_service.evaluate_metrics(ds_id, use_cache=False)
    qa_b_before = before["qa.local_assets"].result.data
    assert qa_b_before is not None
    # Same-MD5 backfill: aaaa1111 has 2 sends (1 exists, 1 missing path -> both covered!)
    assert qa_b_before["sticker"]["send_hit"] == 2
    assert qa_b_before["sticker"]["send_total"] == 3
    assert qa_b_before["sticker"]["unique_md5_hit"] == 1
    assert qa_b_before["sticker"]["unique_md5_total"] == 2
    assert qa_b_before["sticker"]["top_n_hit"] == 1

    # Remove resources/ completely from disk!
    shutil.rmtree(exp_dir / "resources")

    after, _ = c.workbench_service.evaluate_metrics(ds_id, use_cache=False)
    # Every Class-A metric is 100% byte-for-byte identical
    for mid in ("group.overview", "time.rhythm", "time.daily", "media.overview", "emote.overview"):
        assert after[mid].result.model_dump() == before[mid].result.model_dump()

    # Class-B drops cleanly to 0 (VALID_ZERO)
    qa_b_after = after["qa.local_assets"].result
    assert qa_b_after.availability == AvailabilityStatus.VALID_ZERO
    assert qa_b_after.data is not None
    assert qa_b_after.data["sticker"]["send_hit"] == 0
    assert qa_b_after.data["sticker"]["unique_md5_hit"] == 0
    assert qa_b_after.data["sticker"]["top_n_hit"] == 0


def test_offline_html_preview_privacy_canary_and_xss_safety(tmp_path: Path) -> None:
    """Offline HTML preview leaks ZERO remark/uid/uin, masks hidden members, and neutralizes XSS."""
    canary_remark = "CANARY_REMARK_999"
    xss_payload = '</script><script>alert("xss")</script>'

    s_hidden = make_sender(
        "uid_secret_12345",
        uin="998877665",
        group_card="隐藏群友真名",
        nickname="隐藏昵称",
        remark=canary_remark,
        title=f"UNIQUE_HIDDEN_TITLE_777{xss_payload}",
    )
    s_visible = make_sender(
        "uid_vis_67890",
        uin="554433221",
        group_card=f"可见群友{xss_payload}",
        remark=canary_remark,
    )
    raw_msgs = [
        make_message(
            "x1",
            seq="1",
            ts_ms=1760000001000,
            sender=s_hidden,
            elements=[{"type": "text", "data": {"text": f"私密发言 {xss_payload}"}}],
        ),
        make_message(
            "x2",
            seq="2",
            ts_ms=1760000002000,
            sender=s_visible,
            elements=[
                {
                    "type": "reply",
                    "data": {"referencedMessageId": "x1", "senderName": canary_remark},
                },
                {"type": "text", "data": {"text": "回复一下"}},
            ],
        ),
    ]
    exp_dir = write_chunked_export(
        tmp_path / "html_exp",
        raw_msgs,
        chat_info=make_chat_info(name=f"测试群{xss_payload}"),
    )

    app = create_app(AppConfig(data_dir=tmp_path / "html_db"))
    container = app.state.container
    res = container.import_service.import_source(str(exp_dir))

    # Hide first member in share mode
    container.import_service.update_member_governance(
        res.group.group_id,
        MemberKey("uid:uid_secret_12345"),
        hide_in_share=True,
    )

    client = TestClient(app)
    html_resp = client.get(f"/api/datasets/{res.dataset.dataset_id}/preview/html")
    assert html_resp.status_code == 200
    body = html_resp.text

    # Privacy invariants: zero remark, zero uid/uin, zero hidden real name, zero raw message text
    assert canary_remark not in body
    assert "uid_secret_12345" not in body
    assert "998877665" not in body
    assert "uid_vis_67890" not in body
    assert "554433221" not in body
    assert "隐藏群友真名" not in body
    assert "隐藏昵称" not in body
    assert "私密发言" not in body
    assert "成员#01" in body

    # Security invariants: CSP present and raw XSS script breakout sequence never appears unescaped
    assert "Content-Security-Policy" in body
    assert '</script><script>alert("xss")</script>' not in body
    assert '<script>alert("xss")</script>' not in body
    # Hidden member's unique title is also redacted in both bundle & HTML
    assert "UNIQUE_HIDDEN_TITLE_777" not in body
    bundle_resp = client.get(f"/api/datasets/{res.dataset.dataset_id}/preview/bundle")
    assert "UNIQUE_HIDDEN_TITLE_777" not in bundle_resp.text


def test_member_filter_funnel_same_second_order_and_dst_day_bounds(tmp_path: Path) -> None:
    """Verify member filter != cross-window, windowed funnel algebra, source-order seq, & DST."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    h1 = make_sender("u_e1", uin="801", group_card="甲")
    h2 = make_sender("u_e2", uin="802", group_card="乙")
    tz = "America/Los_Angeles"
    t_dst_day = int(datetime(2026, 3, 8, 12, 30, tzinfo=ZoneInfo(tz)).timestamp() * 1000)
    t_next_day = int(datetime(2026, 3, 9, 0, 30, tzinfo=ZoneInfo(tz)).timestamp() * 1000)

    # Source order has same-second seq inversion (seq 2 before seq 1 at t_dst_day)
    raw_msgs = [
        make_message(
            "e2",
            seq="2",
            ts_ms=t_dst_day,
            sender=h2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "e1"}},
                {"type": "text", "data": {"text": "同秒倒序后发"}},
            ],
        ),
        make_message(
            "e1",
            seq="1",
            ts_ms=t_dst_day,
            sender=h1,
            elements=[{"type": "text", "data": {"text": "同秒倒序先发"}}],
        ),
        make_message(
            "e3",
            seq="3",
            ts_ms=t_next_day,
            sender=h1,
            elements=[{"type": "text", "data": {"text": "次日凌晨"}}],
        ),
    ]
    exp = write_chunked_export(tmp_path / "edge_exp", raw_msgs)
    c = build_container(AppConfig(data_dir=tmp_path / "edge_db"))
    ds_id = c.import_service.import_source(str(exp)).dataset.dataset_id

    # 1. Source-order same-second seq inversion detected accurately
    ev_full, _ = c.workbench_service.evaluate_domain_metrics(ds_id, timezone=tz)
    assert ev_full["qa.diagnostics"].result.data is not None
    assert ev_full["qa.diagnostics"].result.data["out_of_order_same_second_count"] == 1

    # 2. DST spring-forward day (23h): calendar[0] drilldown returns ONLY 2026-03-08 messages
    assert ev_full["time.daily"].result.data is not None
    day0 = ev_full["time.daily"].result.data["calendar"][0]
    assert day0["date"] == "2026-03-08"
    assert day0["count"] == 2
    hits = c.workbench_service.search_dataset(
        ds_id, start_ts_ms=day0["start_ts_ms"], end_ts_ms=day0["end_ts_ms"]
    )
    assert hits.total == 2

    # 3. Member filter without time window -> cross_window == 0 and filtered inversions == 0
    ev_mem, _ = c.workbench_service.evaluate_domain_metrics(ds_id, member_keys=["uid:u_e2"])
    assert ev_mem["qa.diagnostics"].result.data is not None
    assert ev_mem["social.interactions"].result.data is not None
    assert ev_mem["qa.diagnostics"].result.data["cross_window_reply_count"] == 0
    assert ev_mem["qa.diagnostics"].result.data["out_of_order_same_second_count"] == 0
    assert ev_mem["social.interactions"].result.data["cross_window_reply_count"] == 0

    # 4. Time-windowed funnel obeys parsed - duplicate == unique
    ev_win, _ = c.workbench_service.evaluate_domain_metrics(ds_id, start_ts_ms=t_next_day)
    assert ev_win["group.overview"].result.data is not None
    funnel = ev_win["group.overview"].result.data["funnel"]
    assert funnel["valid_message_count"] == 1
    assert (
        funnel["parsed_record_count"] - funnel["duplicate_record_count"]
        == funnel["unique_message_count"]
    )
