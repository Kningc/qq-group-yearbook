"""M2.2 tests: Star/Triangle/Disconnected exact metrics, Louvain seed=42, bot scope, evolution."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.config import AppConfig
from app.domain.entities import InteractionEdge
from app.domain.enums import AvailabilityStatus, InteractionScope
from app.domain.ids import GroupId, MemberKey, MsgId
from app.main import create_app
from app.measure.context import MeasureFilter
from app.measure.domains.network_graph import compute_full_graph_metrics
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export


def _edge(mid: str, u: str, v: str, *, at: bool = True, reply: bool = False) -> InteractionEdge:
    return InteractionEdge(
        group_id=GroupId("grp_test"),
        msg_id=MsgId(mid),
        from_member=MemberKey(u),
        to_member=MemberKey(v),
        via_at=at,
        via_reply=reply,
        is_self=False,
        is_all=False,
    )


def test_exact_star_triangle_and_disconnected_graph_metrics() -> None:
    """Verify exact degree, betweenness, density, clustering, triangles, & isolated nodes."""
    # 1. Bidirectional Star graph: center C connected to leaves L1, L2, L3, L4 (N=5, E=8)
    star_nodes = ["C", "L1", "L2", "L3", "L4"]
    star_edges: list[InteractionEdge] = []
    idx = 0
    for leaf in ("L1", "L2", "L3", "L4"):
        idx += 1
        star_edges.append(_edge(f"s{idx}", "C", leaf))
        idx += 1
        star_edges.append(_edge(f"s{idx}", leaf, "C"))

    star = compute_full_graph_metrics(star_nodes, star_edges)
    assert star["summary"]["node_count"] == 5
    assert star["summary"]["directed_edge_count"] == 8
    assert star["summary"]["density"] == pytest.approx(8 / (5 * 4), abs=1e-5)
    assert star["summary"]["avg_clustering"] == pytest.approx(0.0, abs=1e-5)
    assert star["summary"]["closed_triangles"] == 0
    assert star["summary"]["reciprocity"] == pytest.approx(1.0, abs=1e-5)
    by_node = {n["member_key"]: n for n in star["nodes"]}
    assert by_node["C"]["in_degree"] == 4
    assert by_node["C"]["out_degree"] == 4
    assert by_node["C"]["betweenness"] == pytest.approx(1.0, abs=1e-5)
    assert by_node["L1"]["betweenness"] == pytest.approx(0.0, abs=1e-5)

    # 2. Complete Triangle graph: A <-> B <-> C <-> A (N=3, E=6)
    tri_nodes = ["A", "B", "C"]
    tri_edges = [
        _edge("t1", "A", "B"),
        _edge("t2", "B", "A"),
        _edge("t3", "B", "C"),
        _edge("t4", "C", "B"),
        _edge("t5", "C", "A"),
        _edge("t6", "A", "C"),
    ]
    tri = compute_full_graph_metrics(tri_nodes, tri_edges)
    assert tri["summary"]["density"] == pytest.approx(1.0, abs=1e-5)
    assert tri["summary"]["avg_clustering"] == pytest.approx(1.0, abs=1e-5)
    assert tri["summary"]["closed_triangles"] == 1
    assert tri["summary"]["isolated_node_count"] == 0

    # 3. Disconnected graph with 2 communities + 1 isolated 0-degree speaker node "ISO"
    disc_nodes = ["A1", "A2", "A3", "B1", "B2", "B3", "ISO"]
    disc_edges = [
        _edge("d1", "A1", "A2"),
        _edge("d2", "A2", "A1"),
        _edge("d3", "A2", "A3"),
        _edge("d4", "A3", "A2"),
        _edge("d5", "A1", "A3"),
        _edge("d6", "A3", "A1"),
        _edge("d7", "B1", "B2"),
        _edge("d8", "B2", "B1"),
        _edge("d9", "B2", "B3"),
        _edge("d10", "B3", "B2"),
        _edge("d11", "B1", "B3"),
        _edge("d12", "B3", "B1"),
    ]
    run1 = compute_full_graph_metrics(disc_nodes, disc_edges)
    run2 = compute_full_graph_metrics(disc_nodes, disc_edges)

    assert run1["summary"]["node_count"] == 7
    assert run1["summary"]["isolated_node_count"] == 1
    assert run1["summary"]["closed_triangles"] == 2
    assert run1["summary"]["community_count"] == 2
    # Fixed seed=42 determinism check
    assert run1["communities"] == run2["communities"]
    assert run1["nodes"] == run2["nodes"]
    iso_node = next(n for n in run1["nodes"] if n["member_key"] == "ISO")
    assert iso_node["is_isolated"] is True
    assert iso_node["community_id"] is None


def test_view_edge_filtering_invariance_bot_invalidation_evolution_and_pairs(
    tmp_path: Path,
) -> None:
    """Verify min_weight invariance, bot_roster invalidation, monthly evolution, & pair compare."""
    canary = "CANARY_REMARK_NET_888"
    h1 = make_sender("u_h1", uin="101", group_card="核心甲", remark=canary)
    h2 = make_sender("u_h2", uin="102", group_card="搭档乙")
    h3 = make_sender("u_h3", uin="103", group_card="路人丙")
    h_iso = make_sender("u_iso", uin="104", group_card="独行丁")
    bot = make_sender("u_bot", uin="901", group_card="群播报Bot")

    t_jan = 1767225600000  # 2026-01-01 00:00 UTC (08:00 CST)
    t_feb = 1769904000000  # 2026-02-01 00:00 UTC
    t_feb_end = 1772236800000  # 2026-02-28 00:00 UTC (completes both Jan and Feb!)

    msgs = [
        # Jan: h1 <-> h2 strong pair (weight 3 + 2), h1 -> h3 (weight 1), h_iso speaks alone
        make_message(
            "m1",
            seq="1",
            ts_ms=t_jan + 1000,
            sender=h1,
            elements=[{"type": "text", "data": {"text": "算法 架构 讨论开始"}}],
        ),
        make_message(
            "m2",
            seq="2",
            ts_ms=t_jan + 6000,
            sender=h2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m1", "senderName": canary}},
                {"type": "text", "data": {"text": "算法 架构 我赞同"}},
            ],
        ),
        make_message(
            "m3",
            seq="3",
            ts_ms=t_jan + 16000,
            sender=h1,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m2"}},
                {"type": "at", "data": {"atType": 2, "uid": "u_h2", "uin": "102"}},
                {"type": "text", "data": {"text": "继续聊算法"}},
            ],
        ),
        make_message(
            "m4",
            seq="4",
            ts_ms=t_jan + 22000,
            sender=h2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m3"}},
                {"type": "text", "data": {"text": "好的算法搞定"}},
            ],
        ),
        make_message(
            "m5",
            seq="5",
            ts_ms=t_jan + 30000,
            sender=h1,
            elements=[
                {"type": "at", "data": {"atType": 2, "uid": "u_h2", "uin": "102"}},
                {"type": "text", "data": {"text": "再来一次"}},
            ],
        ),
        make_message(
            "m6",
            seq="6",
            ts_ms=t_jan + 35000,
            sender=h1,
            elements=[
                {"type": "at", "data": {"atType": 2, "uid": "u_h3", "uin": "103"}},
                {"type": "text", "data": {"text": "叫一下丙"}},
            ],
        ),
        make_message(
            "m7",
            seq="7",
            ts_ms=t_jan + 40000,
            sender=h_iso,
            elements=[{"type": "text", "data": {"text": "我只是路过说一句"}}],
        ),
        # Bot interaction in Jan
        make_message(
            "m8",
            seq="8",
            ts_ms=t_jan + 50000,
            sender=bot,
            elements=[
                {"type": "inline_keyboard", "data": {"botAppid": "555"}},
                {"type": "text", "data": {"text": "每日播报"}},
            ],
        ),
        make_message(
            "m9",
            seq="9",
            ts_ms=t_jan + 55000,
            sender=h1,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m8"}},
                {"type": "text", "data": {"text": "查询天气"}},
            ],
        ),
        # Feb: h2 <-> h3 become active pair
        make_message(
            "m10",
            seq="10",
            ts_ms=t_feb + 1000,
            sender=h3,
            elements=[{"type": "text", "data": {"text": "二月新话题"}}],
        ),
        make_message(
            "m11",
            seq="11",
            ts_ms=t_feb + 5000,
            sender=h2,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m10"}},
                {"type": "text", "data": {"text": "二月回应"}},
            ],
        ),
        make_message(
            "m12",
            seq="12",
            ts_ms=t_feb_end + 10000,
            sender=h3,
            elements=[
                {"type": "reply", "data": {"referencedMessageId": "m11"}},
                {"type": "text", "data": {"text": "二月互回"}},
            ],
        ),
    ]

    exp = write_chunked_export(tmp_path / "net_exp", msgs)
    app = create_app(AppConfig(data_dir=tmp_path / "net_db"))
    c = app.state.container
    res = c.import_service.import_source(str(exp))
    gid = res.group.group_id
    ds_id = res.dataset.dataset_id
    client = TestClient(app)

    # 1. View-layer min_weight filter MUST NOT change underlying full-graph summary or node metrics!
    net_w1 = client.get(f"/api/datasets/{ds_id}/network", params={"min_weight": 1}).json()
    net_w3 = client.get(f"/api/datasets/{ds_id}/network", params={"min_weight": 3}).json()
    assert len(net_w1["view_edges"]) > len(net_w3["view_edges"])
    assert net_w1["summary"] == net_w3["summary"]
    assert net_w1["nodes"] == net_w3["nodes"]
    assert net_w1["communities"] == net_w3["communities"]
    assert canary not in str(net_w1)

    # 2. Prime cross.bot_human and social.network caches, then confirm bot -> exact invalidation!
    ev_bh_before, _ = c.workbench_service.evaluate_metrics(
        ds_id,
        metric_ids=["cross.bot_human", "social.network"],
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert ev_bh_before["cross.bot_human"].result.data["bot_human_edge_count"] == 0
    assert ev_bh_before["social.network"].result.data["partition"]["human_only"] == 8

    c.workbench_service.confirm_bots(gid, {MemberKey("uid:u_bot"): True})

    ev_bh_after, _ = c.workbench_service.evaluate_metrics(
        ds_id,
        metric_ids=["cross.bot_human", "social.network"],
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert ev_bh_after["cross.bot_human"].cache_hit is False
    assert ev_bh_after["social.network"].cache_hit is False
    assert ev_bh_after["cross.bot_human"].result.data["bot_human_edge_count"] == 1
    assert ev_bh_after["social.network"].result.data["partition"] == {
        "all": 8,
        "human_only": 7,
        "bot_human": 1,
        "bot_bot": 0,
    }

    # Unconfirm bot -> invalidates back to 0 bot_human
    c.workbench_service.confirm_bots(gid, {MemberKey("uid:u_bot"): False})
    ev_bh_un, _ = c.workbench_service.evaluate_metrics(
        ds_id,
        metric_ids=["cross.bot_human"],
        filters=MeasureFilter(interaction_scope=InteractionScope.HUMAN_ONLY),
    )
    assert ev_bh_un["cross.bot_human"].cache_hit is False
    assert ev_bh_un["cross.bot_human"].result.data["bot_human_edge_count"] == 0

    # 3. Monthly relationship evolution across 2026-01 & 2026-02
    evo_resp = client.get(f"/api/datasets/{ds_id}/network/evolution")
    assert evo_resp.status_code == 200
    assert canary not in evo_resp.text
    evo = evo_resp.json()
    assert evo["availability"] == AvailabilityStatus.OK.value
    assert evo["granularity"] == "monthly"
    assert evo["touched_months"] == ["2026-01", "2026-02"]
    assert evo["complete_months"] == ["2026-01", "2026-02"]
    assert [p["period"] for p in evo["periods"]] == ["2026-01", "2026-02"]
    assert len(evo["core_trajectories"]) >= 2
    assert len(evo["pair_trajectories"]) >= 1

    # 4. Pair comparison API: h1 <-> h2 bidirectional counts, latencies, shared topics, safe msgs
    pair_resp = client.get(f"/api/datasets/{ds_id}/pairs/uid:u_h1/uid:u_h2")
    assert pair_resp.status_code == 200
    assert canary not in pair_resp.text
    pair = pair_resp.json()
    assert pair["a_to_b"]["total"] == 2
    assert pair["b_to_a"]["total"] == 2
    assert pair["reciprocity_balance"] == pytest.approx(1.0, abs=1e-4)
    assert pair["direction_diff"] == 0
    assert pair["latency_a_replies_b"]["median_ms"] == 10000.0
    assert pair["latency_b_replies_a"]["median_ms"] == 5500.0
    shared_terms = [t["term"] for t in pair["shared_topics"]]
    assert "算法" in shared_terms
    assert len(pair["representative_messages"]) >= 3


@pytest.mark.parametrize("days", [13, 14, 15, 21, 43, 58, 59, 60])
def test_evolution_strict_equal_complete_windows(tmp_path: Path, days: int) -> None:
    """Steady daily activity produces strictly equal weights across all sliding-window spans."""
    t0 = 1767225600000  # 2026-01-01 00:00 UTC
    day_ms = 86_400_000
    s1 = make_sender("u1", uin="501", group_card="稳态甲")
    s2 = make_sender("u2", uin="502", group_card="稳态乙")
    msgs = []
    for d in range(days):
        for j in range(5):
            idx = d * 5 + j
            elems: list[dict[str, object]] = [{"type": "text", "data": {"text": "日常讨论"}}]
            if j > 0:
                elems.insert(0, {"type": "reply", "data": {"referencedMessageId": f"m{idx - 1}"}})
            msgs.append(
                make_message(
                    f"m{idx}",
                    seq=str(idx + 1),
                    ts_ms=t0 + d * day_ms + j * 1000,
                    sender=s1 if j % 2 == 0 else s2,
                    elements=elems,
                )
            )
    exp = write_chunked_export(tmp_path / f"evo_{days}", msgs)
    app = create_app(AppConfig(data_dir=tmp_path / f"db_{days}"))
    ds_id = app.state.container.import_service.import_source(str(exp)).dataset.dataset_id
    evo = app.state.container.network_service.get_evolution(ds_id).evolution
    weights = [int(p["total_weight"]) for p in evo.periods]
    if days < 14:
        assert evo.availability == AvailabilityStatus.INSUFFICIENT_SAMPLE
        assert weights == []
    elif days >= 59:
        assert evo.granularity == "monthly"
        assert evo.complete_months == ["2026-01", "2026-02"]
        assert weights == [31 * 4, 28 * 4]
    else:
        assert evo.granularity == "sliding_window"
        assert len(weights) >= 2
        assert len(set(weights)) == 1
        assert evo.window_days is not None and evo.window_days >= 7


def test_evolution_sparse_tail_exclusion_never_shifts_start_date(tmp_path: Path) -> None:
    """When only days 1, 2, and 15 are active, tail day 15 is excluded (never shifts start)."""
    t0 = 1767225600000  # 2026-01-01 00:00 UTC
    day_ms = 86_400_000
    s1 = make_sender("u1", uin="601", group_card="稀疏甲")
    s2 = make_sender("u2", uin="602", group_card="稀疏乙")
    msgs = []
    for day, replies in ((1, 12), (2, 4), (15, 30)):
        for offset in range(replies + 1):
            idx = len(msgs)
            elems: list[dict[str, object]] = [{"type": "text", "data": {"text": "稀疏互动"}}]
            if offset > 0:
                elems.insert(0, {"type": "reply", "data": {"referencedMessageId": f"m{idx - 1}"}})
            msgs.append(
                make_message(
                    f"m{idx}",
                    seq=str(idx + 1),
                    ts_ms=t0 + (day - 1) * day_ms + offset * 1000,
                    sender=s1 if offset % 2 == 0 else s2,
                    elements=elems,
                )
            )
    exp = write_chunked_export(tmp_path / "evo_sparse", msgs)
    app = create_app(AppConfig(data_dir=tmp_path / "db_sparse"))
    ds_id = app.state.container.import_service.import_source(str(exp)).dataset.dataset_id
    evo = app.state.container.network_service.get_evolution(ds_id).evolution
    assert evo.availability == AvailabilityStatus.INSUFFICIENT_SAMPLE
    assert evo.periods == []
    assert evo.window_days == 7
    assert evo.excluded_partial_days == 1
