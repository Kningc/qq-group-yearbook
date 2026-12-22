"""Multi-import conflict variant isolation, lossless delete rollback, and six-layer counts."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.config import AppConfig
from app.container import build_container
from app.domain.enums import InteractionScope
from app.domain.errors import DuplicateImportError, GroupMismatchError
from app.domain.ids import MsgId

from tests.fixtures.qce_factory import (
    make_chat_info,
    make_message,
    make_metadata,
    make_sender,
    write_chunked_export,
)


def test_conflict_variants_isolation_and_lossless_delete_rollback(tmp_path: Path) -> None:
    """Importing A & B with factual conflict preserves both views; deleting B restores A 100%."""
    alice = make_sender("u_alice", uin="30001", group_card="甲", nickname="甲昵称")
    bob = make_sender("u_bob", uin="30002", group_card="乙", nickname="乙昵称")
    carol = make_sender("u_carol", uin="30003", group_card="丙", nickname="丙昵称")

    # Shared msg 1001: normal text in A, recalled in B (factual conflict!).
    m1001_in_a = make_message(
        "1001",
        seq="1",
        ts_ms=1760000001000,
        sender=alice,
        elements=[{"type": "text", "data": {"text": "导入A中尚未撤回的原话"}}],
        recalled=False,
        system=False,
    )
    m1001_in_b = make_message(
        "1001",
        seq="1",
        ts_ms=1760000001000,
        sender=alice,
        raw_type="system",
        elements=[{"type": "system", "data": {"subType": "recall"}}],
        recalled=True,
        system=True,
    )
    # Shared identical msg 1004 (must share 1 variant_hash, zero redundancy).
    m1004_shared = make_message(
        "1004",
        seq="4",
        ts_ms=1760000004000,
        sender=bob,
        elements=[{"type": "text", "data": {"text": "两边完全一致的消息"}}],
    )
    # A-only msg 1002 replying to 1003 (which only exists in B -> Dataset(A) must NOT borrow!)
    m1002_only_a = make_message(
        "1002",
        seq="2",
        ts_ms=1760000002000,
        sender=bob,
        elements=[
            {"type": "reply", "data": {"referencedMessageId": "1003"}},
            {"type": "text", "data": {"text": "A独有且引用B中消息"}},
        ],
    )
    # B-only msg 1003 by Carol
    m1003_only_b = make_message(
        "1003",
        seq="3",
        ts_ms=1760000001500,
        sender=carol,
        elements=[{"type": "text", "data": {"text": "仅B存在的原消息"}}],
    )

    dir_a = write_chunked_export(
        tmp_path / "export_a",
        [m1001_in_a, m1002_only_a, m1004_shared],
        metadata=make_metadata({"exportedAt": "2026-12-01T10:00:00+08:00"}),
        resources={"images/only_a.png": b"PNG_A"},
    )
    dir_b = write_chunked_export(
        tmp_path / "export_b",
        [m1001_in_b, m1003_only_b, m1004_shared],
        metadata=make_metadata({"exportedAt": "2026-12-10T10:00:00+08:00"}),
        resources={"images/only_b.png": b"PNG_B"},
    )

    # Standalone baselines for A and B
    c_only_a = build_container(AppConfig(data_dir=tmp_path / "db_only_a"))
    base_a = c_only_a.import_service.import_source(str(dir_a))
    base_a_msgs = list(c_only_a.dataset_repo.open_view(base_a.dataset.dataset_id).iter_messages())

    c_only_b = build_container(AppConfig(data_dir=tmp_path / "db_only_b"))
    base_b = c_only_b.import_service.import_source(str(dir_b))
    base_b_msgs = list(c_only_b.dataset_repo.open_view(base_b.dataset.dataset_id).iter_messages())

    # Combined DB: import A then import B
    c = build_container(AppConfig(data_dir=tmp_path / "db_combined"))
    imp_a = c.import_service.import_source(str(dir_a))
    imp_b = c.import_service.import_source(str(dir_b))
    assert imp_a.group.group_id == imp_b.group.group_id

    # Duplicate manifest idempotency guard
    with pytest.raises(DuplicateImportError):
        c.import_service.import_source(str(dir_a))

    # Check shared identical message 1004 stored ONLY 1 variant row; conflicting 1001 stored 2!
    with c.db.read_connection() as conn:
        v_1001 = conn.execute(
            "SELECT COUNT(*) AS c FROM message_variants WHERE msg_id = '1001'"
        ).fetchone()
        v_1004 = conn.execute(
            "SELECT COUNT(*) AS c FROM message_variants WHERE msg_id = '1004'"
        ).fetchone()
        assert v_1001 is not None and int(v_1001["c"]) == 2
        assert v_1004 is not None and int(v_1004["c"]) == 1

    # Invariant 1: Dataset(A) & Dataset(B) match standalone imports 100%!
    view_a = c.dataset_repo.open_view(imp_a.dataset.dataset_id)
    view_b = c.dataset_repo.open_view(imp_b.dataset.dataset_id)
    assert view_a.get_counts() == base_a.counts
    assert view_b.get_counts() == base_b.counts
    assert [m.model_dump(exclude={"group_id"}) for m in view_a.iter_messages()] == [
        m.model_dump(exclude={"group_id"}) for m in base_a_msgs
    ]
    assert [m.model_dump(exclude={"group_id"}) for m in view_b.iter_messages()] == [
        m.model_dump(exclude={"group_id"}) for m in base_b_msgs
    ]

    # Dataset(A) must NOT borrow reply target 1003 from unselected import B!
    assert list(view_a.iter_interactions(InteractionScope.ALL)) == []

    # Merged Dataset(A + B) resolves reply 1002 -> 1003 and picks B's newer variant for 1001
    merged_ds = c.import_service.create_dataset(
        imp_a.group.group_id,
        "A+B Merged",
        [imp_a.import_record.import_id, imp_b.import_record.import_id],
    )
    view_merged = c.dataset_repo.open_view(merged_ds.dataset_id)
    merged_counts = view_merged.get_counts()
    assert merged_counts.input_record_count == 6
    assert merged_counts.parsed_record_count == 6
    assert merged_counts.duplicate_record_count == 2  # 1001 & 1004 overlap
    assert merged_counts.unique_message_count == 4
    assert merged_counts.valid_message_count == 3  # 1001 is recalled in winning B variant
    m1001_merged = view_merged.get_message(MsgId("1001"))
    assert m1001_merged is not None and m1001_merged.is_recalled is True
    merged_edges = list(view_merged.iter_interactions(InteractionScope.ALL))
    assert len(merged_edges) == 1
    assert str(merged_edges[0].from_member) == "uid:u_bob"
    assert str(merged_edges[0].to_member) == "uid:u_carol"

    # Invariant 2: Delete B -> A's original variant, canonical table, and counts 100% restored!
    assert c.import_service.delete_import(imp_b.import_record.import_id) is True

    with c.db.read_connection() as conn:
        # 1003 (B-only) is gone; 1001 rolled back to A's non-recalled variant with 1 variant row!
        row_1003 = conn.execute("SELECT * FROM messages WHERE msg_id = '1003'").fetchone()
        assert row_1003 is None
        row_1001 = conn.execute("SELECT * FROM messages WHERE msg_id = '1001'").fetchone()
        assert row_1001 is not None
        assert int(row_1001["is_recalled"]) == 0
        assert str(row_1001["clean_text"]) == "导入A中尚未撤回的原话"
        v_1001_after = conn.execute(
            "SELECT COUNT(*) AS c FROM message_variants WHERE msg_id = '1001'"
        ).fetchone()
        assert v_1001_after is not None and int(v_1001_after["c"]) == 1
        cf_1001 = conn.execute(
            "SELECT conflict_flag FROM message_sources WHERE msg_id = '1001'"
        ).fetchone()
        assert cf_1001 is not None and int(cf_1001["conflict_flag"]) == 0

    assert view_a.get_counts() == base_a.counts
    assert [m.model_dump(exclude={"group_id"}) for m in view_a.iter_messages()] == [
        m.model_dump(exclude={"group_id"}) for m in base_a_msgs
    ]


def test_cross_group_dataset_merge_is_forbidden(tmp_path: Path) -> None:
    """Datasets may never combine imports belonging to different groups."""
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    d1 = write_chunked_export(tmp_path / "g1", [], chat_info=make_chat_info(peer_uid="111111"))
    d2 = write_chunked_export(tmp_path / "g2", [], chat_info=make_chat_info(peer_uid="222222"))

    r1 = c.import_service.import_source(str(d1))
    r2 = c.import_service.import_source(str(d2))

    with pytest.raises(GroupMismatchError):
        c.import_service.create_dataset(
            r1.group.group_id,
            "Invalid cross-group",
            [r1.import_record.import_id, r2.import_record.import_id],
        )


@pytest.mark.parametrize("after_delete", [False, True])
def test_single_import_member_isolation_and_card_rollback(
    tmp_path: Path, after_delete: bool
) -> None:
    """Dataset(A) isolates A's members/cards from B, and deleting B restores A's cards."""
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    svc = c.import_service

    dir_a = write_chunked_export(
        tmp_path / "A",
        [
            make_message(
                "1",
                seq="1",
                ts_ms=1760000001000,
                sender=make_sender("u_1", group_card="甲"),
                elements=[{"type": "text", "data": {"text": "hello"}}],
            )
        ],
    )
    a = svc.import_source(str(dir_a))
    baseline = [str(m.display_name) for m in svc.get_dataset_summary(a.dataset.dataset_id).members]
    assert baseline == ["甲"]

    dir_b = write_chunked_export(
        tmp_path / "B",
        [
            make_message(
                "1",
                seq="1",
                ts_ms=1760000001000,
                sender=make_sender("u_1", group_card="新甲"),
                elements=[{"type": "text", "data": {"text": "hello"}}],
            ),
            make_message(
                "2",
                seq="2",
                ts_ms=1760000002000,
                sender=make_sender("u_2", group_card="乙"),
                elements=[{"type": "text", "data": {"text": "world"}}],
            ),
        ],
    )
    b = svc.import_source(str(dir_b))
    if after_delete:
        svc.delete_import(b.import_record.import_id)
        # Group-level surviving member profile must also roll back to "甲".
        m1 = c.member_repo.get_member(
            a.group.group_id, next(iter(c.member_repo.list_members(a.group.group_id))).member_key
        )
        assert m1 is not None and m1.latest_group_card == "甲"

    assert [
        str(m.display_name) for m in svc.get_dataset_summary(a.dataset.dataset_id).members
    ] == baseline


def test_inferred_export_time_falls_back_to_import_order(tmp_path: Path) -> None:
    """Weak (inferred) directory timestamps must not outrank a later import's imported_at_ms."""
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    svc = c.import_service
    sender = make_sender("u_1", group_card="甲")

    d_first = write_chunked_export(
        tmp_path / "export_20261220_120000",
        [
            make_message(
                "1",
                seq="1",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "older_import"}}],
            )
        ],
    )
    d_second = write_chunked_export(
        tmp_path / "export_20261210_120000",
        [
            make_message(
                "1",
                seq="1",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "newer_import"}}],
            )
        ],
    )
    r1 = svc.import_source(str(d_first))
    r2 = svc.import_source(str(d_second))
    merged = svc.create_dataset(
        r1.group.group_id,
        "AB",
        [r1.import_record.import_id, r2.import_record.import_id],
    )
    first_msg = next(c.dataset_repo.open_view(merged.dataset_id).iter_messages())
    assert first_msg.clean_text == "newer_import"


def test_single_import_interactions_never_borrow_unselected_uin_mapping(tmp_path: Path) -> None:
    """Importing B with (uid:u_2, uin:2) must not alter Dataset(A)'s UIN targets or edge counts."""
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    svc = c.import_service

    # In A: u_1 replies to u_2 (whose sender has NO uin in A!) AND @mentions uin="2" (no uid).
    sender_1 = make_sender("u_1", uin="1", group_card="甲")
    sender_2_no_uin = {"uid": "u_2", "name": "乙", "groupCard": "乙"}
    m1 = make_message(
        "1",
        seq="1",
        ts_ms=1760000001000,
        sender=sender_2_no_uin,
        elements=[{"type": "text", "data": {"text": "原消息"}}],
    )
    m2 = make_message(
        "2",
        seq="2",
        ts_ms=1760000002000,
        sender=sender_1,
        elements=[
            {"type": "reply", "data": {"referencedMessageId": "1"}},
            {"type": "at", "data": {"atType": 2, "uin": "2"}},
            {"type": "text", "data": {"text": "回复并艾特"}},
        ],
    )
    dir_a = write_chunked_export(tmp_path / "A", [m1, m2], chunk_count=1)
    imp_a = svc.import_source(str(dir_a))

    def snapshot_a() -> tuple[list[tuple[str, str, bool, bool]], dict[str, int]]:
        view = c.dataset_repo.open_view(imp_a.dataset.dataset_id)
        edges = [
            (str(e.from_member), str(e.to_member), e.via_at, e.via_reply)
            for e in view.iter_interactions(InteractionScope.ALL)
        ]
        summary = svc.get_dataset_summary(imp_a.dataset.dataset_id)
        return edges, summary.interaction_counts

    baseline_edges, baseline_counts = snapshot_a()
    assert len(baseline_edges) == 2

    # Import B supplies the (uid:u_2, uin:2) mapping!
    sender_2_with_uin = make_sender("u_2", uin="2", group_card="乙")
    dir_b = write_chunked_export(
        tmp_path / "B",
        [
            make_message(
                "3",
                seq="3",
                ts_ms=1760000003000,
                sender=sender_2_with_uin,
                elements=[{"type": "text", "data": {"text": "补齐uin"}}],
            )
        ],
        chunk_count=1,
    )
    imp_b = svc.import_source(str(dir_b))

    # Dataset(A) edges and 4-way counts must stay 100% identical to standalone A!
    assert snapshot_a() == (baseline_edges, baseline_counts)

    # Deleting B also keeps Dataset(A) 100% identical.
    svc.delete_import(imp_b.import_record.import_id)
    assert snapshot_a() == (baseline_edges, baseline_counts)


def test_three_import_per_message_priority_consistency(tmp_path: Path) -> None:
    """Import order A(t10), B(t30, unrelated msg), C(t20, msg 1): canonical table and view agree."""
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    svc = c.import_service
    sender = make_sender("u_1", uin="1", group_card="甲")

    dir_a = write_chunked_export(
        tmp_path / "A",
        [
            make_message(
                "1",
                seq="1",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "from_A"}}],
            )
        ],
        metadata=make_metadata({"exportedAt": "2026-12-01T10:00:00+08:00"}),
    )
    dir_b = write_chunked_export(
        tmp_path / "B",
        [
            make_message(
                "2",
                seq="2",
                ts_ms=1760000002000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "from_B_unrelated"}}],
            )
        ],
        metadata=make_metadata({"exportedAt": "2026-12-20T10:00:00+08:00"}),
    )
    dir_c = write_chunked_export(
        tmp_path / "C",
        [
            make_message(
                "1",
                seq="1",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "from_C"}}],
            )
        ],
        metadata=make_metadata({"exportedAt": "2026-12-10T10:00:00+08:00"}),
    )

    ra = svc.import_source(str(dir_a))
    rb = svc.import_source(str(dir_b))
    rc = svc.import_source(str(dir_c))

    merged = svc.create_dataset(
        ra.group.group_id,
        "ABC",
        [
            ra.import_record.import_id,
            rb.import_record.import_id,
            rc.import_record.import_id,
        ],
    )
    merged_m1 = c.dataset_repo.open_view(merged.dataset_id).get_message(MsgId("1"))
    assert merged_m1 is not None and merged_m1.clean_text == "from_C"

    with c.db.read_connection() as conn:
        row = conn.execute("SELECT clean_text FROM messages WHERE msg_id = '1'").fetchone()
    assert row is not None and str(row["clean_text"]) == "from_C"
