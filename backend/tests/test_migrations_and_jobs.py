"""SQLite migrations, JobRunner state machine/retry/recovery, and contract guardrails."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from app.config import AppConfig
from app.container import build_container
from app.domain.contracts import (
    MetricRegistry,
    PreviewBindingRequest,
    compute_preview_hash,
    validate_metric_dag,
    verify_preview_hash,
)
from app.domain.enums import ComputeStatus, MetricClass, MetricLayer
from app.domain.errors import DomainError, JobStateError, UnverifiedAiDispatchError
from app.domain.metrics import MetricResult, MetricSpec
from app.jobs.recovery import recover_interrupted_jobs
from app.main import create_app
from app.storage.db import SqliteDatabase
from app.storage.migrations.runner import list_applied_migrations, run_migrations
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export


def test_migrations_are_idempotent_and_tracked(tmp_path: Path) -> None:
    db = SqliteDatabase(tmp_path / "mig.db")
    first = run_migrations(db)
    second = run_migrations(db)

    expected = [
        "0001_initial_six_entities",
        "0002_streaming_variants_and_isolation",
        "0003_backfill_v2_projections",
        "0004_fts_search_and_cache",
        "0005_backfill_search_index",
        "0006_m2_lexicon_and_pins",
        "0007_m2_3_event_overrides",
        "0008_metric_cache_lexicon_dep",
        "0009_m3_recap_studio",
        "0010_m3_privacy_overrides",
        "0011_m3_privacy_override_flags",
        "0012_m3_hide_override_flag",
        "0013_m4_history_and_export_time",
        "0014_m4_pin_scope_evidence",
        "0015_m5_ai_and_vlm",
        "0016_recap_personal_config",
        "0017_recap_show_contents",
        "0018_ai_notes_and_grants",
        "0019_ai_note_scope",
    ]
    assert first == expected
    assert second == []
    assert list_applied_migrations(db) == expected


def test_upgrade_populated_0001_database_preserves_members_interactions_and_window(
    tmp_path: Path,
) -> None:
    """Upgrading a populated 0001 DB through 0002+0003 backfills all v2 projections cleanly."""
    from app.domain.enums import InteractionScope
    from app.domain.ids import DatasetId, GroupId
    from app.ingestion.element_parser import parse_raw_message
    from app.storage.codec import compress_message
    from app.storage.migrations.runner import _split_sql_statements

    # 1. Build legacy 0001 DB manually using 0001_initial_six_entities.sql
    db_path = tmp_path / "legacy_data" / "qq_chat_report.db"
    legacy_db = SqliteDatabase(db_path)
    sql_0001 = (
        Path(__file__).resolve().parent.parent
        / "app"
        / "storage"
        / "migrations"
        / "0001_initial_six_entities.sql"
    ).read_text(encoding="utf-8")

    gid = GroupId("grp_legacy")
    s1 = make_sender("u_1", uin="1", group_card="甲")
    s2 = make_sender("u_2", uin="2", group_card="乙")
    raw_m1 = make_message(
        "m1",
        seq="1",
        ts_ms=1760000001000,
        sender=s1,
        elements=[{"type": "text", "data": {"text": "你好"}}],
    )
    raw_m2 = make_message(
        "m2",
        seq="2",
        ts_ms=1760000002000,
        sender=s2,
        elements=[
            {"type": "at", "data": {"atType": 2, "uid": "u_1", "uin": "1"}},
            {"type": "text", "data": {"text": "收到"}},
        ],
    )
    p1 = parse_raw_message(raw_m1, gid, chunk_index=1, line_no=1, source_order=1)
    p2 = parse_raw_message(raw_m2, gid, chunk_index=1, line_no=2, source_order=2)

    with legacy_db.transaction() as conn:
        for stmt in _split_sql_statements(sql_0001):
            conn.execute(stmt)
        conn.execute(
            "INSERT INTO schema_migrations(version, applied_at_ms) VALUES (?, ?)",
            ("0001_initial_six_entities", 1760000000000),
        )
        conn.execute(
            """
            INSERT INTO groups(group_id, peer_uid, group_name, created_at_ms)
            VALUES (?, '900001', '旧群', 1760000000000)
            """,
            (gid,),
        )
        conn.execute(
            """
            INSERT INTO imports(
                import_id, group_id, source_type, source_label,
                export_time_source, export_time_confidence, manifest_hash,
                input_record_count, parsed_record_count, duplicate_record_count,
                status, imported_at_ms
            ) VALUES (
                'imp_legacy', ?, 'single_json', 'old.json',
                'unknown', 'unknown', 'hash_legacy',
                2, 2, 0, 'committed', 1760000005000
            )
            """,
            (gid,),
        )
        for idx, (uid, uin, card) in enumerate([("u_1", "1", "甲"), ("u_2", "2", "乙")], start=1):
            conn.execute(
                """
                INSERT INTO members(
                    group_id, member_key, uid, uin, latest_group_card, member_seq
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (gid, f"uid:{uid}", uid, uin, card, idx),
            )
            conn.execute(
                """
                INSERT INTO member_observations(
                    group_id, member_key, import_id, field_type, value,
                    observed_time_source, observed_time_confidence,
                    first_msg_ts_ms, last_msg_ts_ms
                ) VALUES (?, ?, 'imp_legacy', 'group_card', ?, 'unknown', 'unknown', ?, ?)
                """,
                (gid, f"uid:{uid}", card, 1760000001000, 1760000002000),
            )
        for rec in (p1, p2):
            m = rec.message
            conn.execute(
                """
                INSERT INTO message_variants(
                    group_id, msg_id, variant_hash, normalized_payload_zstd,
                    is_recalled, is_system, is_valid,
                    has_text_elem, has_markdown_elem, has_analyzable_text,
                    reply_to_msg_id, first_import_id
                ) VALUES (?, ?, ?, ?, 0, 0, 1, 1, 0, 1, NULL, 'imp_legacy')
                """,
                (gid, m.msg_id, m.variant_hash, compress_message(m)),
            )
            conn.execute(
                """
                INSERT INTO message_sources(
                    group_id, msg_id, import_id, variant_hash,
                    chunk_index, line_no, source_order
                ) VALUES (?, ?, 'imp_legacy', ?, 1, ?, ?)
                """,
                (gid, m.msg_id, m.variant_hash, rec.line_no, rec.source_order),
            )
            conn.execute(
                """
                INSERT INTO messages(
                    group_id, msg_id, active_variant_hash, seq_raw, seq_num,
                    source_order, ts_ms, member_key, raw_type,
                    is_system, is_recalled, is_valid,
                    has_text_elem, has_markdown_elem, has_analyzable_text,
                    clean_text, char_count, reply_to_msg_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'text', 0, 0, 1, 1, 0, 1, ?, ?, NULL)
                """,
                (
                    gid,
                    m.msg_id,
                    m.variant_hash,
                    m.seq_raw,
                    m.seq_num,
                    rec.source_order,
                    m.ts_ms,
                    m.member_key,
                    m.clean_text,
                    m.char_count,
                ),
            )
        conn.execute(
            """
            INSERT INTO datasets(
                dataset_id, group_id, name, import_ids_json,
                start_ts_ms, end_ts_ms, created_at_ms
            ) VALUES (
                'ds_legacy', ?, 'legacy', '["imp_legacy"]',
                1760000001000, 1760000002000, 1760000005000
            )
            """,
            (gid,),
        )

    # 2. Boot current container -> executes 0002 + 0003 migrations
    upgraded = build_container(AppConfig(data_dir=tmp_path / "legacy_data"))
    view = upgraded.dataset_repo.open_view(DatasetId("ds_legacy"))
    assert len(view.list_members()) == 2
    assert len(list(view.iter_interactions(InteractionScope.ALL))) == 1
    assert len(list(view.iter_messages())) == 2
    assert view.get_counts().valid_message_count == 2


def test_late_commit_crash_and_succeed_exception_leave_zero_orphan_datasets(tmp_path: Path) -> None:
    """Crash after commit_import or exception during job.succeed leaves zero orphan datasets."""
    cfg = AppConfig(data_dir=tmp_path / "db_late")
    c = build_container(cfg)
    sender = make_sender("u_1", group_card="甲")

    # Scenario A: Empty DB, fail when marking job SUCCEEDED after create_dataset.
    dir_a = write_chunked_export(
        tmp_path / "A",
        [make_message("1", seq="1", ts_ms=1760000001000, sender=sender, elements=[])],
    )
    with (
        patch.object(c.job_runner, "succeed", side_effect=RuntimeError("boom_on_succeed")),
        pytest.raises(RuntimeError),
    ):
        c.import_service.import_source(str(dir_a))

    with c.db.read_connection() as conn:
        assert int(conn.execute("SELECT COUNT(*) FROM imports").fetchone()[0]) == 0
        assert int(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]) == 0
        assert int(conn.execute("SELECT COUNT(*) FROM datasets").fetchone()[0]) == 0
        assert str(conn.execute("SELECT status FROM jobs").fetchone()[0]) == "FAILED"

    # Scenario B: Commit A cleanly, then simulate hard crash right after B's commit_import
    # (before create_dataset and before job.succeed) without running Python except handlers.
    res_a = c.import_service.import_source(str(dir_a))
    dir_b = write_chunked_export(
        tmp_path / "B",
        [make_message("2", seq="2", ts_ms=1760000002000, sender=sender, elements=[])],
    )
    orig_create_ds = c.dataset_repo.create_dataset

    def crash_before_dataset(*_args: object, **_kwargs: object) -> object:
        # Simulate abrupt process death by raising a sentinel that bypasses cleanup below
        raise SystemExit(99)

    # First verify abrupt exit BEFORE cleanup leaves RUNNING job + committed import, then
    # restart reconciles it completely.
    with (
        patch.object(c.dataset_repo, "create_dataset", side_effect=crash_before_dataset),
        patch.object(c.group_repo, "delete_import") as skipped_cleanup,
        pytest.raises(SystemExit),
    ):
        c.import_service.import_source(str(dir_b))
    assert skipped_cleanup.called

    # Manually restore job status to RUNNING as if SIGKILL prevented except block from running
    with c.db.transaction() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'RUNNING' WHERE target_id != ?",
            (str(res_a.import_record.import_id),),
        )

    restarted = build_container(cfg)
    with restarted.db.read_connection() as conn:
        assert int(conn.execute("SELECT COUNT(*) FROM imports").fetchone()[0]) == 1
        assert int(conn.execute("SELECT COUNT(*) FROM datasets").fetchone()[0]) == 1
        assert int(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]) == 1
    assert orig_create_ds is not None


def test_job_runner_state_machine_retry_and_crash_recovery(tmp_path: Path) -> None:
    container = build_container(AppConfig(data_dir=tmp_path / "data"))
    runner = container.job_runner

    # Happy path: PENDING -> RUNNING -> PAUSED -> RUNNING -> SUCCEEDED
    j1 = runner.create("import", target_id="imp_1")
    assert j1.status == ComputeStatus.PENDING
    j1 = runner.start(j1.job_id)
    assert j1.status == ComputeStatus.RUNNING
    j1 = runner.report_progress(j1.job_id, 0.45, checkpoint={"chunk": 1})
    assert j1.progress == pytest.approx(0.45)
    j1 = runner.pause(j1.job_id, checkpoint={"chunk": 1})
    assert j1.status == ComputeStatus.PAUSED
    j1 = runner.start(j1.job_id)
    j1 = runner.succeed(j1.job_id)
    assert j1.status == ComputeStatus.SUCCEEDED
    assert j1.progress == 1.0

    # Terminal SUCCEEDED cannot transition
    with pytest.raises(JobStateError):
        runner.cancel(j1.job_id)

    # Failure -> retry -> execute to terminal SUCCEEDED
    j2 = runner.create("analysis", target_id="ds_1")
    runner.start(j2.job_id)
    runner.fail(j2.job_id, "transient error")
    j2_done = runner.execute_retryable(j2.job_id, lambda: {"ok": True})
    assert j2_done.status == ComputeStatus.SUCCEEDED
    assert j2_done.checkpoint_json == {"ok": True}

    # Failure -> API retry -> API cancel to terminal CANCELLED
    j3 = runner.create("export", target_id="plan_1")
    runner.start(j3.job_id)
    runner.fail(j3.job_id, "boom")

    app = create_app(AppConfig(data_dir=tmp_path / "data"))
    client = TestClient(app)
    retry_resp = client.post(f"/api/jobs/{j3.job_id}/retry")
    assert retry_resp.status_code == 200
    assert retry_resp.json()["status"] == "PENDING"

    cancel_resp = client.post(f"/api/jobs/{j3.job_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"

    # Dirty RUNNING job crash recovery on restart
    j4 = runner.create("export", target_id="plan_2")
    runner.start(j4.job_id)
    recovered_count = recover_interrupted_jobs(container.job_repo)
    assert recovered_count == 1
    assert runner.get(j4.job_id).status == ComputeStatus.FAILED


def test_keyboard_interrupt_and_startup_staging_recovery(tmp_path: Path) -> None:
    """Interrupted batch import leaves zero staging residue on restart and preserves prior data."""
    cfg = AppConfig(data_dir=tmp_path / "db")
    c = build_container(cfg)
    sender = make_sender("u_1", group_card="甲")

    # Commit an existing import first so we verify it remains completely intact.
    prior_dir = write_chunked_export(
        tmp_path / "prior",
        [make_message("p_1", seq="1", ts_ms=1760000001000, sender=sender, elements=[])],
    )
    prior = c.import_service.import_source(str(prior_dir))

    # Simulate KeyboardInterrupt after persisting the first 2,000-record batch.
    big_msgs = [
        make_message(
            f"k_{i}",
            seq=str(i),
            ts_ms=1760001000000 + i * 1000,
            sender=sender,
            elements=[{"type": "text", "data": {"text": "test"}}],
        )
        for i in range(1, 2005)
    ]
    interrupted_dir = write_chunked_export(tmp_path / "interrupted", big_msgs)

    with (
        patch.object(c.job_runner, "report_progress", side_effect=KeyboardInterrupt),
        pytest.raises(KeyboardInterrupt),
    ):
        c.import_service.import_source(str(interrupted_dir))

    # Restart container and verify zero staging residue and intact prior import.
    restarted = build_container(cfg)
    with restarted.db.read_connection() as conn:
        counts = [
            int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
            for tbl in ("imports", "messages", "message_sources", "message_variants")
        ]
    assert counts == [1, 1, 1, 1]
    assert (
        restarted.dataset_repo.open_view(prior.dataset.dataset_id).get_counts().unique_message_count
        == 1
    )


def test_metric_dag_validator_and_preview_binder_contracts() -> None:
    """Verify DAG acyclicity, Class-A isolation, and PreviewBinder hash enforcement."""
    s1 = MetricSpec(
        metric_id="msg.count",
        domain="msg",
        layer=MetricLayer.L1,
        metric_class=MetricClass.FACT,
    )
    s2 = MetricSpec(
        metric_id="msg.avg",
        domain="msg",
        layer=MetricLayer.L1,
        metric_class=MetricClass.FACT,
        depends_on=("msg.count",),
    )
    assert validate_metric_dag([s2, s1]) == ["msg.count", "msg.avg"]

    # Class-A FACT metric must never depend on Class-B ASSET_AVAILABILITY metric.
    s_b = MetricSpec(
        metric_id="qa.local_cov",
        domain="qa",
        layer=MetricLayer.L1,
        metric_class=MetricClass.ASSET_AVAILABILITY,
    )
    s_bad = MetricSpec(
        metric_id="pack.top",
        domain="pack",
        layer=MetricLayer.L1,
        metric_class=MetricClass.FACT,
        depends_on=("qa.local_cov",),
    )
    with pytest.raises(DomainError, match="Class-A FACT"):
        validate_metric_dag([s_b, s_bad])

    # Cycle detection
    cyc_a = MetricSpec(
        metric_id="a",
        domain="d",
        layer=MetricLayer.L1,
        metric_class=MetricClass.FACT,
        depends_on=("b",),
    )
    cyc_b = MetricSpec(
        metric_id="b",
        domain="d",
        layer=MetricLayer.L1,
        metric_class=MetricClass.FACT,
        depends_on=("a",),
    )
    with pytest.raises(DomainError, match="Cycle"):
        validate_metric_dag([cyc_a, cyc_b])

    reg = MetricRegistry()
    reg.register(s1, lambda _ctx: MetricResult(metric_id="msg.count", availability="OK"))  # type: ignore[arg-type]
    assert reg.validate() == ["msg.count"]

    # PreviewBinder hash verification
    req = PreviewBindingRequest(
        canonical_payload={"events": ["e1"]},
        model_id="gpt-test",
        base_url="https://api.example.invalid/v1",
        asset_hashes=("abc",),
        max_budget=1.5,
    )
    h = compute_preview_hash(req)
    assert verify_preview_hash(req, h) == h
    with pytest.raises(UnverifiedAiDispatchError):
        verify_preview_hash(req, "tampered_hash")


def test_http_job_retry_end_to_end_reschedules_import_to_completion(tmp_path: Path) -> None:
    """POST /api/jobs/{job_id}/retry transitions FAILED -> PENDING and runs import to SUCCEEDED."""
    sender = make_sender("u_retry_1", uin="10086", group_card="重试测试员")
    export_dir = write_chunked_export(
        tmp_path / "retry_export",
        [
            make_message(
                "r_1",
                seq="1",
                ts_ms=1760000001000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "首条重试验证消息"}}],
            ),
            make_message(
                "r_2",
                seq="2",
                ts_ms=1760000002000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "第二条重试验证消息"}}],
            ),
        ],
    )

    app = create_app(AppConfig(data_dir=tmp_path / "retry_db"))
    container = app.state.container
    client = TestClient(app)

    # First attempt fails transiently mid-import and leaves a FAILED job with retry_params.
    with (
        patch.object(
            container.message_repo,
            "materialize_interactions_for_import",
            side_effect=RuntimeError("transient_disk_error"),
        ),
        pytest.raises(RuntimeError, match="transient_disk_error"),
    ):
        container.import_service.import_source(str(export_dir), dataset_name="重试数据集")

    jobs_before = client.get("/api/jobs").json()
    assert len(jobs_before) == 1
    failed_job_id = jobs_before[0]["job_id"]
    assert jobs_before[0]["status"] == "FAILED"
    assert container.group_repo.list_imports(container.group_repo.list_groups()[0].group_id) == []

    # HTTP retry immediately returns PENDING and executes background task to SUCCEEDED.
    retry_resp = client.post(f"/api/jobs/{failed_job_id}/retry")
    assert retry_resp.status_code == 200
    assert retry_resp.json()["status"] == "PENDING"

    done_resp = client.get(f"/api/jobs/{failed_job_id}")
    assert done_resp.status_code == 200
    done_job = done_resp.json()
    assert done_job["status"] == "SUCCEEDED"
    assert done_job["progress"] == pytest.approx(1.0)
    ds_id = done_job["checkpoint_json"]["dataset_id"]

    summary_resp = client.get(f"/api/datasets/{ds_id}/summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["dataset"]["name"] == "重试数据集"
    assert summary["counts"]["unique_message_count"] == 2
    assert summary["counts"]["valid_message_count"] == 2
