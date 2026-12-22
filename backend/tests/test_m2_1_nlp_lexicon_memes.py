"""M2.1 tests: PMI newwords, lexicon governance + L1 zero-recompute, Log-Odds, memes, memory."""

from __future__ import annotations

from pathlib import Path

from app.config import AppConfig
from app.container import build_container
from app.domain.enums import AvailabilityStatus, InteractionScope, LexiconRuleType
from app.main import create_app
from app.measure.context import MeasureFilter
from app.nlp.newword import NewWordMessageInput, discover_new_words
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export


def test_pmi_newword_discovery_sufficient_and_small_corpus() -> None:
    """Verify PMI+entropy discovers cohesive multi-user/multi-day terms and gates <200 corpus."""
    small = [
        NewWordMessageInput(
            msg_id=f"s{i}",
            member_key=f"uid:u{i % 2}",
            day_key=f"2026-01-0{(i % 2) + 1}",
            ts_ms=1760000000000 + i * 1000,
            clean_text=f"今天讨论星际火锅真香啊{i}",
        )
        for i in range(10)
    ]
    res_small = discover_new_words(small)
    assert res_small.sufficient_corpus is False
    assert any(c.term == "星际火锅" for c in res_small.candidates)

    # Full >= 200 corpus with varied left/right context around a group slang phrase "星灯茶会"
    lefts = ["昨晚", "周末", "明天", "刚刚", "大家", "听说", "准备", "参加", "聊聊", "组织"]
    rights = ["开始了", "真好玩", "很有趣", "人很多", "要延期", "太卷了", "很热闹", "别迟到"]
    big: list[NewWordMessageInput] = []
    for i in range(220):
        if i < 24:
            txt = f"{lefts[i % len(lefts)]}星灯茶会{rights[i % len(rights)]}"
        else:
            txt = f"日常聊天内容第{i}条测试语料随机背景字词苹果香蕉橘子电脑键盘"
        big.append(
            NewWordMessageInput(
                msg_id=f"b{i}",
                member_key=f"uid:u{i % 4}",
                day_key=f"2026-01-{(i % 5) + 1:02d}",
                ts_ms=1760000000000 + i * 60_000,
                clean_text=txt,
            )
        )
    res_big = discover_new_words(big)
    assert res_big.sufficient_corpus is True
    terms = [c.term for c in res_big.candidates]
    assert "星灯茶会" in terms


def test_lexicon_crud_undo_and_exact_l1_zero_recompute(tmp_path: Path) -> None:
    """Lexicon merge/split/alias/exclude/undo rebuilds ONLY FTS tokens & L2; L1 stays 100% HIT."""
    s1 = make_sender("u1", uin="101", group_card="成员甲", remark="CANARY_REMARK_M21")
    s2 = make_sender("u2", uin="102", group_card="成员乙")
    s3 = make_sender("u3", uin="103", group_card="成员丙")

    base_ts = 1760000000000
    raw_msgs = [
        make_message(
            "m1",
            seq="1",
            ts_ms=base_ts,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "星火茶社今晚开黑，星火茶社走起"}}],
        ),
        make_message(
            "m2",
            seq="2",
            ts_ms=base_ts + 86_400_000,
            sender=s2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m1"}},
                {"type": "text", "data": {"text": "收到！星火社也要来参加火锅局"}},
            ],
        ),
        make_message(
            "m3",
            seq="3",
            ts_ms=base_ts + 2 * 86_400_000,
            sender=s3,
            elements=[{"type": "text", "data": {"text": "不要再提噪声水词了，还是星火茶社好玩"}}],
        ),
    ]
    exp = write_chunked_export(tmp_path / "lex_exp", raw_msgs)
    c = build_container(AppConfig(data_dir=tmp_path / "lex_db"))
    res = c.import_service.import_source(str(exp))
    gid = res.group.group_id
    ds_id = res.dataset.dataset_id

    # Prime L1 + L2 caches
    ev_l1_before, _ = c.workbench_service.evaluate_metrics(ds_id)
    ev_word_before, _ = c.workbench_service.evaluate_metrics(ds_id, domain="word")
    assert ev_l1_before["group.overview"].cache_hit is False
    assert ev_l1_before["social.interactions"].cache_hit is False
    assert ev_word_before["word.overview"].cache_hit is False

    # Confirm second run hits both L1 and L2
    ev_l1_hit, _ = c.workbench_service.evaluate_metrics(ds_id)
    ev_word_hit, _ = c.workbench_service.evaluate_metrics(ds_id, domain="word")
    assert ev_l1_hit["group.overview"].cache_hit is True
    assert ev_l1_hit["social.interactions"].cache_hit is True
    assert ev_word_hit["word.overview"].cache_hit is True

    # 1. Add MERGE rule "星火茶社"
    m_res = c.lexicon_memory_service.add_rule(
        gid, rule_type=LexiconRuleType.MERGE, source_term="星火茶社"
    )
    assert m_res.lexicon_version == 2
    assert m_res.rebuilt_fts_token_docs >= 1
    assert m_res.invalidated_cache_entries >= 1

    # CRITICAL INVARIANT: L1 stays 100% cache_hit=True with ZERO recompute & ZERO value change!
    ev_l1_after, _ = c.workbench_service.evaluate_metrics(ds_id)
    assert ev_l1_after["group.overview"].cache_hit is True
    assert ev_l1_after["time.rhythm"].cache_hit is True
    assert ev_l1_after["social.interactions"].cache_hit is True
    assert (
        ev_l1_after["social.interactions"].result.model_dump()
        == ev_l1_before["social.interactions"].result.model_dump()
    )

    # L2 word.overview is invalidated & recomputed with "星火茶社" intact!
    ev_word_after, _ = c.workbench_service.evaluate_metrics(ds_id, domain="word")
    assert ev_word_after["word.overview"].cache_hit is False
    cloud_map = {item["term"]: item for item in ev_word_after["word.overview"].result.data["cloud"]}
    assert "星火茶社" in cloud_map
    # Single-message repetition test: m1 repeats "星火茶社" twice -> doc_freq=2 (m1+m3), tf=3!
    assert cloud_map["星火茶社"]["doc_freq"] == 2
    assert cloud_map["星火茶社"]["tf"] == 3

    # 2. Add ALIAS rule: "星火社" -> "星火茶社" -> now m2 also counts toward "星火茶社" (doc_freq=3)
    a_res = c.lexicon_memory_service.add_rule(
        gid,
        rule_type=LexiconRuleType.ALIAS,
        source_term="星火社",
        canonical_term="星火茶社",
    )
    assert a_res.lexicon_version == 3
    ev_word_alias, _ = c.workbench_service.evaluate_metrics(ds_id, domain="word")
    cloud_alias = {
        item["term"]: item for item in ev_word_alias["word.overview"].result.data["cloud"]
    }
    assert cloud_alias["星火茶社"]["doc_freq"] == 3

    # 3. Add EXCLUDE rule + SPLIT rule
    ex_res = c.lexicon_memory_service.add_rule(
        gid, rule_type=LexiconRuleType.EXCLUDE, source_term="水词"
    )
    assert ex_res.rule is not None
    c.lexicon_memory_service.add_rule(
        gid,
        rule_type=LexiconRuleType.SPLIT,
        source_term="火锅局",
        target_terms=["火锅", "聚会"],
    )
    ev_word_split, _ = c.workbench_service.evaluate_metrics(ds_id, domain="word")
    cloud_split = {
        item["term"]: item for item in ev_word_split["word.overview"].result.data["cloud"]
    }
    assert "水词" not in cloud_split
    assert "火锅" in cloud_split and "聚会" in cloud_split

    # 4. Undo SPLIT rule -> "聚会" disappears; remove EXCLUDE rule
    u_res = c.lexicon_memory_service.undo_last(gid)
    assert u_res.undone_entry is not None
    assert u_res.undone_entry.source_term == "火锅局"
    c.lexicon_memory_service.remove_rule(gid, ex_res.rule.rule_id)

    # L1 STILL untouched across all lexicon mutations!
    ev_l1_final, _ = c.workbench_service.evaluate_metrics(ds_id)
    assert ev_l1_final["group.overview"].cache_hit is True
    assert ev_l1_final["social.interactions"].cache_hit is True


def test_mention_rate_dedup_base_zero_guard_and_log_odds_gate(tmp_path: Path) -> None:
    """Verify single-msg repeat != extra mention, base=0 -> growth_pct=None, & Log-Odds gates."""
    s1 = make_sender("u_a", uin="201", group_card="甲")
    s2 = make_sender("u_b", uin="202", group_card="乙")
    s3 = make_sender("u_c", uin="203", group_card="丙")

    # Month 1 (2026-01): 25 msgs from s1 (signature word "星穹铁道") + 5 from s2 (<30 gate)
    # Month 2 (2026-02): 35 msgs from s1/s2/s3 introducing brand-new word "黑神话" (prev=0!)
    t_jan = 1767225600000  # 2026-01-01 00:00:00 UTC
    t_feb = 1769904000000  # 2026-02-01 00:00:00 UTC
    msgs = []
    seq = 1
    for i in range(30):
        sender = s1 if i < 25 else s2
        txt = "星穹铁道 抽卡 攻略" if sender == s1 else "今天 吃面 散步"
        msgs.append(
            make_message(
                f"j{seq}",
                seq=str(seq),
                ts_ms=t_jan + i * 3_600_000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": txt}}],
            )
        )
        seq += 1

    # s1 gets 10 more msgs (total 35 >= 30); s2 gets 30 more (total 35 >= 30); s3 gets 32 (>= 30)
    for i in range(10):
        msgs.append(
            make_message(
                f"f{seq}",
                seq=str(seq),
                ts_ms=t_feb + i * 3_600_000,
                sender=s1,
                elements=[{"type": "text", "data": {"text": "星穹铁道 星穹铁道 星穹铁道 真好玩"}}],
            )
        )
        seq += 1
    for i in range(30):
        msgs.append(
            make_message(
                f"f{seq}",
                seq=str(seq),
                ts_ms=t_feb + (10 + i) * 3_600_000,
                sender=s2,
                elements=[{"type": "text", "data": {"text": "拉面 烧烤 黑神话 通关"}}],
            )
        )
        seq += 1
    for i in range(32):
        msgs.append(
            make_message(
                f"f{seq}",
                seq=str(seq),
                ts_ms=t_feb + (40 + i) * 3_600_000,
                sender=s3,
                elements=[{"type": "text", "data": {"text": "编程 算法 架构 黑神话"}}],
            )
        )
        seq += 1

    exp = write_chunked_export(tmp_path / "trends_exp", msgs)
    c = build_container(AppConfig(data_dir=tmp_path / "trends_db"))
    imp_res = c.import_service.import_source(str(exp))
    ds_id = imp_res.dataset.dataset_id
    c.lexicon_memory_service.add_rule(
        imp_res.group.group_id, rule_type=LexiconRuleType.MERGE, source_term="星穹铁道"
    )
    c.lexicon_memory_service.add_rule(
        imp_res.group.group_id, rule_type=LexiconRuleType.MERGE, source_term="黑神话"
    )

    # 1. Base=0 guard in monthly new_entry: prev_doc_freq==0 -> growth_pct MUST be None!
    ev_topic, _ = c.workbench_service.evaluate_metrics(ds_id, domain="topic")
    trends = ev_topic["topic.trends"].result.data
    assert trends is not None
    new_entries = {e["term"]: e for e in trends["monthly"]["new_entry"]}
    assert "黑神话" in new_entries
    assert new_entries["黑神话"]["prev_doc_freq"] == 0
    assert new_entries["黑神话"]["growth_pct"] is None
    assert new_entries["黑神话"]["delta_rate"] > 0

    # 2. Single-message triple repetition counts once for doc_freq (35 msgs) vs 55 tf!
    ev_word, _ = c.workbench_service.evaluate_metrics(ds_id, domain="word")
    word_ov = ev_word["word.overview"].result.data
    assert word_ov is not None
    cloud = {c["term"]: c for c in word_ov["cloud"]}
    assert cloud["星穹铁道"]["doc_freq"] == 35
    assert cloud["星穹铁道"]["tf"] == 55

    # 3. Log-Odds personal fingerprint: all 3 members eligible (>=30 texts & >=3 speakers)
    habit = ev_word["word.habit"].result
    assert habit.availability == AvailabilityStatus.OK
    assert habit.data is not None
    by_mk = {m["member_key"]: m for m in habit.data["members"]}
    assert by_mk["uid:u_a"]["eligible"] is True
    assert by_mk["uid:u_a"]["terms"][0]["term"] == "星穹铁道"
    assert by_mk["uid:u_b"]["terms"][0]["term"] in {"拉面", "烧烤"}
    assert by_mk["uid:u_c"]["terms"][0]["term"] in {"编程", "算法", "架构"}

    # 4. Under time filter restricting to Jan only (2 speakers, <30 msgs each) -> gated!
    ev_small, _ = c.workbench_service.evaluate_metrics(
        ds_id,
        domain="word",
        filters=MeasureFilter(end_ts_ms=t_feb - 1, interaction_scope=InteractionScope.ALL),
    )
    assert ev_small["word.habit"].result.availability == AvailabilityStatus.INSUFFICIENT_SAMPLE


def test_memes_repeat_vs_spam_numeric_filters_and_memory_archaeology_api(tmp_path: Path) -> None:
    """Verify multi-person repeat chains != single-user spam, numeric filters, & memory/pins API."""
    canary = "CANARY_REMARK_MEM_777"
    s1 = make_sender("u1", uin="301", group_card="复读甲", remark=canary)
    s2 = make_sender("u2", uin="302", group_card="复读乙")
    s3 = make_sender("u3", uin="303", group_card="复读丙")

    d1 = 1767225600000
    d2 = d1 + 86_400_000
    msgs = [
        # Single-user spam (4x by s1) -> MUST be excluded from multi-person repeat chains!
        make_message(
            "sp1",
            seq="1",
            ts_ms=d1 + 1000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "刷屏测试"}}],
        ),
        make_message(
            "sp2",
            seq="2",
            ts_ms=d1 + 2000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "刷屏测试"}}],
        ),
        make_message(
            "sp3",
            seq="3",
            ts_ms=d1 + 3000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "刷屏测试"}}],
        ),
        make_message(
            "sp4",
            seq="4",
            ts_ms=d1 + 4000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "刷屏测试"}}],
        ),
        # Multi-person repeat chain with 1 interjection: s1 -> (interjection) -> s2 -> s3
        make_message(
            "rp1",
            seq="5",
            ts_ms=d1 + 10_000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "草生绝活"}}],
        ),
        make_message(
            "rp_mid",
            seq="6",
            ts_ms=d1 + 15_000,
            sender=s3,
            elements=[{"type": "text", "data": {"text": "插话一句"}}],
        ),
        make_message(
            "rp2",
            seq="7",
            ts_ms=d1 + 20_000,
            sender=s2,
            elements=[{"type": "text", "data": {"text": "草生绝活"}}],
        ),
        make_message(
            "rp3",
            seq="8",
            ts_ms=d1 + 25_000,
            sender=s3,
            elements=[{"type": "text", "data": {"text": "草生绝活"}}],
        ),
        # Numeric memes vs filtered phone/date/price
        make_message(
            "nm1",
            seq="9",
            ts_ms=d1 + 30_000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "666 手机13812345678 2026年 12:30 99元"}}],
        ),
        make_message(
            "nm2",
            seq="10",
            ts_ms=d2 + 10_000,
            sender=s2,
            elements=[{"type": "text", "data": {"text": "666"}}],
        ),
        make_message(
            "nm3",
            seq="11",
            ts_ms=d2 + 20_000,
            sender=s3,
            elements=[{"type": "text", "data": {"text": "草生绝活 666"}}],
        ),
    ]
    exp = write_chunked_export(tmp_path / "meme_exp", msgs)
    app = create_app(AppConfig(data_dir=tmp_path / "meme_db"))
    c = app.state.container
    res = c.import_service.import_source(str(exp))
    ds_id = str(res.dataset.dataset_id)
    gid = str(res.group.group_id)

    ev_meme, _ = c.workbench_service.evaluate_metrics(res.dataset.dataset_id, domain="meme")
    meme_data = ev_meme["meme.overview"].result.data
    assert meme_data is not None
    assert meme_data["repeat"]["chain_count"] == 1
    assert meme_data["repeat"]["single_user_spam_excluded_count"] == 1
    chain = meme_data["repeat"]["top_chains"][0]
    assert chain["text"] == "草生绝活"
    assert chain["initiator_member_key"] == "uid:u1"
    assert chain["first_distinct_follower_key"] == "uid:u2"

    nums = {n["number"]: n for n in meme_data["numeric"]}
    assert "666" in nums
    assert "13812345678" not in nums
    assert "2026" not in nums
    assert "99" not in nums
    assert meme_data["numeric_stats"]["filtered_reasons"]["phone_number"] == 1

    # HTTP API end-to-end: memory archaeology + pin CRUD + lexicon API + zero remark leak!
    client = TestClient(app)
    mem_resp = client.get(f"/api/datasets/{ds_id}/memory", params={"q": "草生绝活"})
    assert mem_resp.status_code == 200
    assert canary not in mem_resp.text
    mem_body = mem_resp.json()
    assert mem_body["total_hits"] == 4
    assert mem_body["first_observed_msg_id"] == "rp1"
    assert mem_body["first_observed_member_key"] == "uid:u1"
    assert mem_body["first_distinct_follower_member_key"] == "uid:u2"
    assert len(mem_body["first_context"]) >= 2
    assert len(mem_body["peaks"]) >= 1

    pin_create = client.post(
        f"/api/datasets/{ds_id}/pins",
        json={
            "source_type": "memory_term",
            "title": "草生绝活首现",
            "summary": "共命中 4 次",
            "start_ts_ms": d1 + 10_000,
            "end_ts_ms": d2 + 20_000,
            "anchor_msg_id": "rp1",
            "msg_ids": ["rp1", "rp2", "rp3"],
        },
    )
    assert pin_create.status_code == 200
    pin_id = pin_create.json()["pin_id"]
    pins_list = client.get(f"/api/datasets/{ds_id}/pins")
    assert pins_list.status_code == 200 and len(pins_list.json()) == 1
    assert client.delete(f"/api/datasets/{ds_id}/pins/{pin_id}").status_code == 200
    assert client.get(f"/api/datasets/{ds_id}/pins").json() == []

    # Lexicon API smoke
    lex_add = client.post(
        f"/api/groups/{gid}/lexicon",
        json={"rule_type": "merge", "source_term": "草生绝活"},
    )
    assert lex_add.status_code == 200
    assert lex_add.json()["lexicon_version"] == 2
    lex_undo = client.post(f"/api/groups/{gid}/lexicon/undo")
    assert lex_undo.status_code == 200
    assert lex_undo.json()["rules"] == []


def test_upgrade_0007_invalidates_stale_habit_and_same_second_preserves_order(
    tmp_path: Path,
) -> None:
    """Upgrading from 0007 drops stale 2.1.0 word.habit cache while keeping L1/network intact,
    and same-second messages preserve numeric seq and source order across search/memory/timelines.
    """
    from app.storage.migrations.runner import run_migrations

    t0 = 1767225600000
    senders = [make_sender(f"u{i}", uin=str(200 + i), group_card=f"成员{i}") for i in range(3)]
    msgs = [
        make_message(
            f"m{i}",
            seq=str(i),
            ts_ms=t0 + i * 1000,
            sender=senders[i % 3],
            elements=[
                {"type": "text", "data": {"text": f"{['红色', '蓝色', '绿色'][i % 3]} 词项{i}"}}
            ],
        )
        for i in range(120)
    ]
    exp = write_chunked_export(tmp_path / "upg_exp", msgs)
    app = create_app(AppConfig(data_dir=tmp_path / "upg_db"))
    c = app.state.container
    ds_id = c.import_service.import_source(str(exp)).dataset.dataset_id

    # Prime L1 + social.network + word.habit caches
    c.workbench_service.evaluate_metrics(
        ds_id, metric_ids=["group.overview", "social.network", "word.habit"]
    )
    # Simulate a 0007 DB with a legacy 2.1.0 word.habit cache row and without 0008 column
    with c.db.transaction() as conn:
        conn.execute(
            "UPDATE metric_cache SET algorithm_version='2.1.0' WHERE metric_id='word.habit'"
        )
        conn.execute("DELETE FROM schema_migrations WHERE version LIKE '0008_%'")
        conn.execute("DROP INDEX idx_metric_cache_group_lexicon")
        conn.execute("ALTER TABLE metric_cache DROP COLUMN depends_on_lexicon")

    applied = run_migrations(c.db)
    assert applied == ["0008_metric_cache_lexicon_dep"]

    # First read after upgrade: word.habit recomputes 2.1.1; L1 & social.network stay warm hits!
    first_after, _ = c.workbench_service.evaluate_metrics(
        ds_id, metric_ids=["group.overview", "social.network", "word.habit"]
    )
    assert first_after["group.overview"].cache_hit is True
    assert first_after["social.network"].cache_hit is True
    assert first_after["word.habit"].cache_hit is False
    assert first_after["word.habit"].spec.algorithm_version == "2.1.1"

    # Second read hits cache and matches fresh (use_cache=False) exactly
    second_after, _ = c.workbench_service.evaluate_metrics(ds_id, metric_ids=["word.habit"])
    fresh, _ = c.workbench_service.evaluate_metrics(
        ds_id, metric_ids=["word.habit"], use_cache=False
    )
    assert second_after["word.habit"].cache_hit is True
    assert (
        first_after["word.habit"].result
        == second_after["word.habit"].result
        == fresh["word.habit"].result
    )

    # Same-second messages with tied seq preserve source order across search/memory/timeline
    tied_msgs = [
        make_message(
            f"m{i}",
            seq="123",
            ts_ms=t0,
            sender=make_sender(f"s{i}", uin=str(300 + i), group_card=f"同秒{i}"),
            elements=[{"type": "text", "data": {"text": "火锅"}}],
        )
        for i in (8, 9, 10)
    ]
    exp2 = write_chunked_export(tmp_path / "tied_exp", tied_msgs)
    ds2 = c.import_service.import_source(str(exp2)).dataset.dataset_id
    mem = c.lexicon_memory_service.search_memory(ds2, query="火锅").result
    tl_item = c.events_media_service.get_timelines(ds2).data["memes"][0]
    assert [mem.first_observed_msg_id, mem.first_distinct_follower_msg_id] == ["m8", "m9"]
    assert [
        tl_item["first_observed_msg_id"],
        tl_item["first_distinct_follower_msg_id"],
    ] == ["m8", "m9"]
