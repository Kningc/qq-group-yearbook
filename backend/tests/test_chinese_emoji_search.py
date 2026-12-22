"""Tests for Per-Term three-tier Chinese & Emoji search, isolation, variants, and context."""

from __future__ import annotations

from pathlib import Path

from app.config import AppConfig
from app.container import build_container
from app.domain.enums import InteractionScope
from app.domain.ids import MemberKey, MsgId
from app.nlp.tokenizer import TermRoute
from app.storage.search import SearchFilter, SqliteSearchEngine

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export


def test_seven_hard_chinese_emoji_search_cases_and_routing(tmp_path: Path) -> None:
    """Verify all 7 hard search categories return 100% accurate matches with zero FTS errors."""
    s1 = make_sender("u_s1", uin="101", group_card="搜索甲")
    s2 = make_sender("u_s2", uin="102", group_card="搜索乙")

    raw_msgs = [
        # 1. Chinese 2-char + ZWJ Emoji
        make_message(
            "m_zwj",
            seq="1",
            ts_ms=1760000001000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "表情包传播太快了 👨‍👩‍👧‍👦 哈哈"}}],
        ),
        # 2. Single / repeated punctuation (halfwidth & fullwidth)
        make_message(
            "m_punct_1",
            seq="2",
            ts_ms=1760000002000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "这是啥?"}}],
        ),
        make_message(
            "m_punct_3",
            seq="3",
            ts_ms=1760000003000,
            sender=s2,
            elements=[{"type": "text", "data": {"text": "离谱？？？"}}],
        ),
        # 3. Whitespace, newlines, and literal quotes
        make_message(
            "m_ws_quote",
            seq="4",
            ts_ms=1760000004000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": '第一行 "经典台词"\n第二行继续'}}],
        ),
        # 4. 1 CJK char + multiple English words
        make_message(
            "m_cjk_eng",
            seq="5",
            ts_ms=1760000005000,
            sender=s2,
            elements=[{"type": "text", "data": {"text": "太典了 DeepSeek Python 联动"}}],
        ),
        # 5. Emoji skin-tone modifier + VS16 variation selector + ZWJ
        make_message(
            "m_emoji_mod",
            seq="6",
            ts_ms=1760000006000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "点赞 👍🏽 爱心 ❤️ 程序员 👩‍💻"}}],
        ),
        make_message(
            "m_emoji_light",
            seq="7",
            ts_ms=1760000007000,
            sender=s2,
            elements=[{"type": "text", "data": {"text": "浅色赞 👍🏻"}}],
        ),
        # 6. Case sensitivity + fullwidth/halfwidth + circled digits
        make_message(
            "m_fw_case",
            seq="8",
            ts_ms=1760000008000,
            sender=s1,
            elements=[{"type": "text", "data": {"text": "ＡＢＣ１２３ ｄｅｅｐｓｅｅｋ ⑥⑥⑥"}}],
        ),
        make_message(
            "m_666_ascii",
            seq="9",
            ts_ms=1760000009000,
            sender=s2,
            elements=[{"type": "text", "data": {"text": "666"}}],
        ),
        # 7. Literal FTS5 reserved operators (AND / OR / NOT / NEAR / * / " / -)
        make_message(
            "m_fts_ops",
            seq="10",
            ts_ms=1760000010000,
            sender=s2,
            elements=[
                {
                    "type": "text",
                    "data": {"text": 'SQL 条件 AND OR NOT NEAR a*b foo-bar "quoted"'},
                }
            ],
        ),
        # Extra message with image & reply for structured filtering
        make_message(
            "m_img_reply",
            seq="11",
            ts_ms=1760000011000,
            sender=s2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m_zwj"}},
                {"type": "text", "data": {"text": "带图传播"}},
                {"type": "image", "data": {"md5": "abc123", "subType": "sticker"}},
            ],
        ),
    ]

    export_dir = write_chunked_export(tmp_path / "search_exp", raw_msgs)
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    res = c.import_service.import_source(str(export_dir))
    ds = res.dataset
    engine = SqliteSearchEngine(c.db)

    def _ids(q: str, **kwargs: object) -> tuple[list[str], list[TermRoute]]:
        sr = engine.search(ds, SearchFilter(query=q, **kwargs))  # type: ignore[arg-type]
        return [str(m.msg_id) for m in sr.messages], [p.route for p in sr.query_plan]

    # Case 1: 传播 👨‍👩‍👧‍👦 -> L1_UNION_L3 + L3_EXACT intersection
    ids, routes = _ids("传播 👨‍👩‍👧‍👦")
    assert ids == ["m_zwj"]
    assert routes == [TermRoute.L1_UNION_L3, TermRoute.L3_EXACT]

    # Case 2: single & repeated punctuation (fullwidth/halfwidth folded)
    ids_q1, _ = _ids("?")
    assert set(ids_q1) == {"m_punct_1", "m_punct_3"}
    ids_q3, _ = _ids("???")
    assert ids_q3 == ["m_punct_3"]
    ids_q3_fw, _ = _ids("？？？")
    assert ids_q3_fw == ["m_punct_3"]

    # Case 3: whitespace, newlines, literal quotes
    ids_nl, _ = _ids('第一行 "经典台词"\n第二行')
    assert ids_nl == ["m_ws_quote"]

    # Case 4: 1 CJK char + multiple English words
    ids_ce, routes_ce = _ids("典 deepseek python")
    assert ids_ce == ["m_cjk_eng"]
    assert routes_ce == [TermRoute.L1_UNION_L3, TermRoute.L1_TOKENS, TermRoute.L1_TOKENS]

    # Case 5: skin-tone modifier + VS16 + ZWJ exact matching
    assert _ids("👍🏽")[0] == ["m_emoji_mod"]
    assert _ids("👍🏻")[0] == ["m_emoji_light"]
    assert _ids("❤️ 👩‍💻")[0] == ["m_emoji_mod"]

    # Case 6: case-insensitive + fullwidth/halfwidth + circled digits preserved
    assert _ids("abc123")[0] == ["m_fw_case"]
    assert set(_ids("DEEPSEEK")[0]) == {"m_cjk_eng", "m_fw_case"}
    ids_c6, routes_c6 = _ids("⑥⑥⑥")
    assert ids_c6 == ["m_fw_case"]  # must NOT match "666"
    assert routes_c6 == [TermRoute.L2_TRIGRAM]
    assert _ids("666")[0] == ["m_666_ascii"]

    # Case 7: FTS5 reserved operators never cause syntax errors and match literally
    assert _ids('AND OR NOT NEAR a*b foo-bar "quoted"')[0] == ["m_fts_ops"]
    assert _ids('"')[0] == ["m_ws_quote", "m_fts_ops"]
    assert _ids("*")[0] == ["m_fts_ops"]

    # >= 3 char CJK trigram phrase
    ids_tri, routes_tri = _ids("表情包")
    assert ids_tri == ["m_zwj"]
    assert routes_tri == [TermRoute.L2_TRIGRAM]

    # Structured filters combined with text
    assert _ids("传播", has_image=True)[0] == ["m_img_reply"]
    assert _ids("传播", has_reply=True)[0] == ["m_img_reply"]
    assert _ids("传播", member_keys=(MemberKey("uid:u_s1"),))[0] == ["m_zwj"]
    assert _ids("", elem_types=("sticker",))[0] == ["m_img_reply"]

    # Context window around m_ws_quote
    ctx = engine.get_message_context(ds, MsgId("m_ws_quote"), before=2, after=2)
    assert ctx is not None
    assert ctx.target_index == 2
    assert [str(m.msg_id) for m in ctx.messages] == [
        "m_punct_1",
        "m_punct_3",
        "m_ws_quote",
        "m_cjk_eng",
        "m_emoji_mod",
    ]


def test_search_single_import_isolation_variant_switch_and_delete_cleanup(tmp_path: Path) -> None:
    """Dataset A never sees Import B's variants/messages; deleting B cleans orphan FTS docs."""
    s1 = make_sender("u_iso_1", uin="201", group_card="隔离甲")
    s_bot = make_sender("u_iso_bot", uin="202", group_card="机器人助手")

    dir_a = write_chunked_export(
        tmp_path / "imp_a",
        [
            make_message(
                "iso_1",
                seq="1",
                ts_ms=1760000001000,
                sender=s1,
                elements=[{"type": "text", "data": {"text": "原始版本苹果"}}],
            ),
            make_message(
                "iso_bot",
                seq="2",
                ts_ms=1760000002000,
                sender=s_bot,
                elements=[
                    {"type": "text", "data": {"text": "机器人播报苹果"}},
                    {"type": "inline_keyboard", "data": {"botAppid": "9999"}},
                ],
            ),
        ],
    )
    dir_b = write_chunked_export(
        tmp_path / "imp_b",
        [
            # Conflicting variant of iso_1 (text changed) + exclusive message iso_b_only
            make_message(
                "iso_1",
                seq="1",
                ts_ms=1760000001000,
                sender=s1,
                elements=[{"type": "text", "data": {"text": "修改版本香蕉"}}],
            ),
            make_message(
                "iso_b_only",
                seq="3",
                ts_ms=1760000003000,
                sender=s1,
                elements=[{"type": "text", "data": {"text": "仅存在于B的芒果"}}],
            ),
        ],
    )

    c = build_container(AppConfig(data_dir=tmp_path / "db_iso"))
    res_a = c.import_service.import_source(str(dir_a), dataset_name="A")
    res_b = c.import_service.import_source(str(dir_b), dataset_name="B")
    engine = SqliteSearchEngine(c.db)

    # Dataset A only sees A's variant ("苹果"), NEVER B's "香蕉" or "芒果"
    assert [
        str(m.msg_id) for m in engine.search(res_a.dataset, SearchFilter(query="苹果")).messages
    ] == ["iso_1", "iso_bot"]
    assert engine.search(res_a.dataset, SearchFilter(query="香蕉")).total == 0
    assert engine.search(res_a.dataset, SearchFilter(query="芒果")).total == 0

    # Dataset B sees B's variant ("香蕉") and "芒果", NOT A's "苹果"
    assert [
        str(m.msg_id) for m in engine.search(res_b.dataset, SearchFilter(query="香蕉")).messages
    ] == ["iso_1"]
    assert [
        str(m.msg_id) for m in engine.search(res_b.dataset, SearchFilter(query="芒果")).messages
    ] == ["iso_b_only"]
    assert engine.search(res_b.dataset, SearchFilter(query="苹果")).total == 0

    # Confirm bot and verify interaction_scope filtering on search
    c.import_service.update_member_governance(
        res_a.group.group_id,
        MemberKey("uid:u_iso_bot"),
        is_bot_confirmed=True,
    )
    bots = {MemberKey("uid:u_iso_bot")}
    human_res = engine.search(
        res_a.dataset,
        SearchFilter(query="苹果", interaction_scope=InteractionScope.HUMAN_ONLY),
        confirmed_bots=bots,
    )
    assert [str(m.msg_id) for m in human_res.messages] == ["iso_1"]

    # Delete Import B -> orphan FTS docs for B are cleanly purged; A remains intact
    c.import_service.delete_import(res_b.import_record.import_id)
    with c.db.read_connection() as conn:
        left_b = conn.execute(
            "SELECT COUNT(*) FROM search_variant_docs "
            "WHERE clean_text LIKE '%香蕉%' OR clean_text LIKE '%芒果%'"
        ).fetchone()[0]
        assert int(left_b) == 0
    assert engine.search(res_a.dataset, SearchFilter(query="苹果")).total == 2


def test_bot_human_search_exact_edge_scope_and_no_cross_import_reply_leak(tmp_path: Path) -> None:
    """bot_human search excludes bot monologues and never borrows unselected imports' replies."""
    human = make_sender("u_bh_h", uin="301", group_card="人类甲", remark="SECRET_MENTION_REMARK")
    bot = make_sender("u_bh_b", uin="302", group_card="机器人乙")

    # Import A has: bot monologue (m1), human dangling reply to m2 (m3), and duplicate @remark text
    dangling_reply = make_message(
        "m3",
        seq="3",
        ts_ms=1760000003000,
        sender=human,
        elements=[
            {"type": "reply", "data": {"referencedMessageId": "m2"}},
            {"type": "text", "data": {"text": "悬空回复"}},
        ],
    )
    dir_a = write_chunked_export(
        tmp_path / "bh_a",
        [
            make_message(
                "m1",
                seq="1",
                ts_ms=1760000001000,
                sender=bot,
                elements=[
                    {"type": "inline_keyboard", "data": {"botAppid": "10"}},
                    {"type": "text", "data": {"text": "机器人独白"}},
                ],
            ),
            dangling_reply,
            make_message(
                "m4",
                seq="4",
                ts_ms=1760000004000,
                sender=bot,
                elements=[
                    {
                        "type": "at",
                        "data": {
                            "uid": "u_bh_h",
                            "uin": "301",
                            "name": "SECRET_MENTION_REMARK",
                            "atType": 2,
                        },
                    },
                    {"type": "text", "data": {"text": "@SECRET_MENTION_REMARK 收到"}},
                ],
                mentions=[{"type": "user", "uid": "u_bh_h", "name": "SECRET_MENTION_REMARK"}],
            ),
        ],
    )
    # Import B contains m2 (by bot) + identical m3 so B resolves m3 -> m2
    dir_b = write_chunked_export(
        tmp_path / "bh_b",
        [
            make_message(
                "m2",
                seq="2",
                ts_ms=1760000002000,
                sender=bot,
                elements=[{"type": "text", "data": {"text": "B中机器人原文"}}],
            ),
            dangling_reply,
        ],
    )

    c = build_container(AppConfig(data_dir=tmp_path / "bh_db"))
    res_a = c.import_service.import_source(str(dir_a), dataset_name="A")
    c.workbench_service.confirm_bots(res_a.group.group_id, {MemberKey("uid:u_bh_b"): True})

    # 1. Duplicate @SECRET_MENTION_REMARK prefix stripped from index, search, and context
    with c.db.read_connection() as conn:
        leak_cnt = conn.execute(
            "SELECT COUNT(*) FROM search_variant_docs "
            "WHERE instr(clean_text_norm, 'secret_mention_remark') > 0"
        ).fetchone()[0]
        assert int(leak_cnt) == 0
    assert (
        c.workbench_service.search_dataset(
            res_a.dataset.dataset_id, query="@SECRET_MENTION_REMARK"
        ).total
        == 0
    )
    ctx = c.workbench_service.get_message_context(res_a.dataset.dataset_id, MsgId("m4"))
    assert all("SECRET_MENTION_REMARK" not in item.rendered_text for item in ctx.items)

    # 2. bot_human search returns ONLY messages with actual bot_human edges (m4, NOT m1 monologue)
    bh_all = c.workbench_service.search_dataset(
        res_a.dataset.dataset_id, interaction_scope=InteractionScope.BOT_HUMAN
    )
    assert [m.msg_id for m in bh_all.items] == ["m4"]

    # 3. Single-import isolation: before B, with B, and after deleting B -> m3 NEVER leaks into A
    def _reply_bh_count() -> int:
        return c.workbench_service.search_dataset(
            res_a.dataset.dataset_id,
            interaction_scope=InteractionScope.BOT_HUMAN,
            has_reply=True,
        ).total

    before = _reply_bh_count()
    res_b = c.import_service.import_source(str(dir_b), dataset_name="B")
    during = _reply_bh_count()
    c.import_service.delete_import(res_b.import_record.import_id)
    after = _reply_bh_count()
    assert [before, during, after] == [0, 0, 0]


def test_duplicate_at_label_markdown_split_text_prefixed_and_email_fidelity(
    tmp_path: Path,
) -> None:
    """Strip duplicate @label across markdown/split/@-prefixed names while preserving emails."""
    target = make_sender("u_em", uin="401", group_card="甲", remark="SecretTag9")
    sender = make_sender("u_sd", uin="402", group_card="乙")
    email_target = make_sender("u_ex", uin="403", group_card="丙", remark="example")

    raw_msgs = [
        make_message(
            "t1",
            seq="1",
            ts_ms=1760000001000,
            sender=target,
            elements=[{"type": "text", "data": {"text": "你好"}}],
        ),
        make_message(
            "t_md",
            seq="2",
            ts_ms=1760000002000,
            sender=sender,
            elements=[
                {
                    "type": "at",
                    "data": {"uid": "u_em", "uin": "401", "name": "SecretTag9", "atType": 2},
                },
                {"type": "markdown", "data": {"content": "@SecretTag9 收到MD"}},
            ],
        ),
        make_message(
            "t_split",
            seq="3",
            ts_ms=1760000003000,
            sender=sender,
            elements=[
                {
                    "type": "at",
                    "data": {"uid": "u_em", "uin": "401", "name": "@SecretTag9", "atType": 2},
                },
                {"type": "text", "data": {"text": "@Secret"}},
                {"type": "text", "data": {"text": "Tag9 收到拆分"}},
            ],
        ),
        make_message(
            "t_email",
            seq="4",
            ts_ms=1760000004000,
            sender=email_target,
            elements=[
                {
                    "type": "at",
                    "data": {"uid": "u_ex", "uin": "403", "name": "example", "atType": 2},
                },
                {"type": "text", "data": {"text": "@example 联系邮箱 team@example.com"}},
            ],
        ),
        make_message(
            "t_dot",
            seq="5",
            ts_ms=1760000005000,
            sender=sender,
            elements=[
                {
                    "type": "at",
                    "data": {"uid": "u_em", "uin": "401", "name": "SecretTag9", "atType": 2},
                },
                {"type": "text", "data": {"text": "@SecretTag9. 收到句点"}},
            ],
        ),
        make_message(
            "t_zwsp",
            seq="6",
            ts_ms=1760000006000,
            sender=sender,
            elements=[
                {
                    "type": "at",
                    "data": {"uid": "u_em", "uin": "401", "name": "SecretTag9", "atType": 2},
                },
                {"type": "text", "data": {"text": "@Secret\u200bTag9 收到零宽"}},
            ],
        ),
        make_message(
            "t_md_under",
            seq="7",
            ts_ms=1760000007000,
            sender=sender,
            elements=[
                {
                    "type": "at",
                    "data": {"uid": "u_em", "uin": "401", "name": "PRIVATE_ALIAS", "atType": 2},
                },
                {"type": "markdown", "data": {"content": "@PRIVATE_ALIAS 收到下划线"}},
            ],
        ),
    ]
    exp = write_chunked_export(tmp_path / "at_edge", raw_msgs)
    c = build_container(AppConfig(data_dir=tmp_path / "at_db"))
    ds_id = c.import_service.import_source(str(exp)).dataset.dataset_id

    with c.db.read_connection() as conn:
        for leak_token in ("secrettag9", "privatealias", "private_alias"):
            leaked = conn.execute(
                "SELECT COUNT(*) FROM search_variant_docs WHERE instr(clean_text_norm, ?) > 0",
                (leak_token,),
            ).fetchone()[0]
            assert int(leaked) == 0

    assert c.workbench_service.search_dataset(ds_id, query="@SecretTag9").total == 0
    assert c.workbench_service.search_dataset(ds_id, query="@PRIVATEALIAS").total == 0
    for mid in ("t_md", "t_split", "t_dot", "t_zwsp", "t_md_under"):
        ctx = c.workbench_service.get_message_context(ds_id, MsgId(mid))
        assert all(
            "SecretTag9" not in item.rendered_text and "PRIVATEALIAS" not in item.rendered_text
            for item in ctx.items
        )

    # Email address stays intact and searchable
    email_msg = c.dataset_repo.open_view(ds_id).get_message(MsgId("t_email"))
    assert email_msg is not None
    assert email_msg.clean_text == "联系邮箱 team@example.com"
    assert c.workbench_service.search_dataset(ds_id, query="team@example.com").total == 1
