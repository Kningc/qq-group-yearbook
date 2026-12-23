"""Tests: parallel topics, event edits, timelines, highlights, segments, cards, LRU cache."""

from __future__ import annotations

import io
import shutil
import time
from pathlib import Path

from app.composite.segmentation import detect_rhythm_segments
from app.config import AppConfig
from app.domain.entities import CanonicalMessage
from app.domain.enums import AvailabilityStatus
from app.domain.ids import GroupId, MemberKey, MsgId, VariantHash
from app.main import create_app
from app.nlp.relay import build_topic_relay
from fastapi.testclient import TestClient
from PIL import Image

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export


def _make_png_bytes(color: tuple[int, int, int], size: tuple[int, int] = (240, 240)) -> bytes:
    img = Image.new("RGB", size, color=color)
    # Add small pixel variance so WebP isn't tiny constant bytes when testing LRU budget
    for x in range(0, size[0], 7):
        for y in range(0, size[1], 7):
            img.putpixel(
                (x, y), ((color[0] + x) % 256, (color[1] + y) % 256, (color[2] + x + y) % 256)
            )
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _canon(
    mid: str,
    mk: str,
    ts_ms: int,
    text: str,
    *,
    reply_to: str | None = None,
) -> CanonicalMessage:
    return CanonicalMessage(
        group_id=GroupId("grp_t"),
        msg_id=MsgId(mid),
        variant_hash=VariantHash("vh"),
        seq_raw=mid,
        seq_num=1,
        ts_ms=ts_ms,
        member_key=MemberKey(mk),
        raw_type="text",
        is_system=False,
        is_recalled=False,
        is_valid=True,
        has_text_elem=True,
        has_markdown_elem=False,
        has_analyzable_text=True,
        clean_text=text,
        char_count=len(text),
        reply_to_msg_id=MsgId(reply_to) if reply_to else None,
    )


def test_dual_parallel_topics_no_cross_talk_and_edge_exclusion() -> None:
    """Interleaved Topic A (GPU) & Topic B (Hotpot) separate cleanly into 2 parallel threads."""
    t0 = 1767225600000
    msgs = [
        _canon("a1", "uid:u1", t0 + 1000, "显卡 显存 训练 模型 报错"),
        _canon("b1", "uid:u3", t0 + 5000, "火锅 牛肉 毛肚 麻辣 锅底"),
        _canon("a2", "uid:u2", t0 + 10_000, "显卡 显存 爆了 调小 批次"),
        _canon("b2", "uid:u4", t0 + 15_000, "火锅 毛肚 必点 牛肉 鲜嫩"),
        _canon("a3", "uid:u1", t0 + 20_000, "模型 训练 显存 终于 稳了", reply_to="a2"),
        _canon("b3", "uid:u3", t0 + 25_000, "麻辣 锅底 配 牛肉 真香"),
    ]
    toks = [m.clean_text.split() for m in msgs]

    relay = build_topic_relay(msgs, toks)
    assert len(relay.threads) == 2
    thread_sets = [set(th.msg_ids) for th in relay.threads]
    assert {"a1", "a2", "a3"} in thread_sets
    assert {"b1", "b2", "b3"} in thread_sets

    # Excluding a soft edge breaks that soft link cleanly
    soft_edges = [e for e in relay.edges if e.edge_kind == "soft_relay"]
    assert len(soft_edges) >= 2
    target_soft = soft_edges[0].edge_id
    relay_after = build_topic_relay(msgs, toks, excluded_edge_ids={target_soft})
    assert all(e.edge_id != target_soft for e in relay_after.edges)


def test_events_overrides_timelines_highlights_and_zero_remark(tmp_path: Path) -> None:
    """Verify event rename/split/merge persistence, spam-free timelines, highlights, & privacy."""
    canary = "CANARY_REMARK_M23_999"
    s1 = make_sender("u1", uin="101", group_card="甲同学", remark=canary)
    s2 = make_sender("u2", uin="102", group_card="乙同学")
    s3 = make_sender("u3", uin="103", group_card="丙同学")

    t0 = 1767225600000
    d_day5 = t0 + 5 * 86_400_000  # 5 days later (revival after >=3 day gap!)
    msgs = []
    seq = 1

    # Burst 1 (12 msgs in 3 minutes) with reply chain + repeat + stickers + two parallel topics
    for i in range(6):
        sender = s1 if i % 2 == 0 else s2
        elems: list[dict[str, object]] = [
            {"type": "text", "data": {"text": "显卡 模型 训练 讨论"}},
            {"type": "image", "data": {"md5": "aaaa1111aaaa1111", "subType": "sticker"}},
        ]
        if i > 0:
            elems.insert(0, {"type": "reply", "data": {"referencedMessageId": f"m{seq - 1}"}})
        msgs.append(
            make_message(
                f"m{seq}", seq=str(seq), ts_ms=t0 + i * 10_000, sender=sender, elements=elems
            )
        )
        seq += 1
    for i in range(6):
        sender = s2 if i % 2 == 0 else s3
        msgs.append(
            make_message(
                f"m{seq}",
                seq=str(seq),
                ts_ms=t0 + 60_000 + i * 10_000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": "神梗起飞"}}],
            )
        )
        seq += 1

    # Single-user sticker spam (should be excluded from multi-user propagation timeline!)
    for i in range(4):
        msgs.append(
            make_message(
                f"m{seq}",
                seq=str(seq),
                ts_ms=t0 + 3_600_000 + i * 5000,
                sender=s1,
                elements=[
                    {"type": "text", "data": {"text": "单人独角戏"}},
                    {"type": "image", "data": {"md5": "9999888877776666", "subType": "sticker"}},
                ],
            )
        )
        seq += 1

    # Quiet background windows between Day 1 and Day 5 so genuine bursts satisfy Z >= 1.8
    for i in range(12):
        msgs.append(
            make_message(
                f"m{seq}",
                seq=str(seq),
                ts_ms=t0 + (i + 3) * 3_600_000,
                sender=s1 if i % 2 == 0 else s2,
                elements=[{"type": "text", "data": {"text": f"日常背景闲聊{i}"}}],
            )
        )
        seq += 1

    # Burst 2 on Day 5 (revival of "神梗起飞" & sticker aaaa1111aaaa1111!)
    for i in range(10):
        sender = [s1, s2, s3][i % 3]
        msgs.append(
            make_message(
                f"m{seq}",
                seq=str(seq),
                ts_ms=d_day5 + i * 10_000,
                sender=sender,
                elements=[
                    {"type": "text", "data": {"text": "神梗起飞"}},
                    {"type": "image", "data": {"md5": "aaaa1111aaaa1111", "subType": "sticker"}},
                ],
            )
        )
        seq += 1

    exp = write_chunked_export(tmp_path / "m23_exp", msgs)
    app = create_app(AppConfig(data_dir=tmp_path / "m23_db"))
    res = app.state.container.import_service.import_source(str(exp))
    ds_id = str(res.dataset.dataset_id)
    client = TestClient(app)

    # 1. Event replay & overrides (rename, split, merge)
    ev_resp = client.get(f"/api/datasets/{ds_id}/events")
    assert ev_resp.status_code == 200
    assert canary not in ev_resp.text
    ev_data = ev_resp.json()
    assert ev_data["availability"] == AvailabilityStatus.OK.value
    assert len(ev_data["events"]) >= 2
    first_evt = ev_data["events"][0]
    second_evt = ev_data["events"][1]

    # Rename persists
    renamed = client.post(
        f"/api/datasets/{ds_id}/events/overrides",
        json={
            "action": "rename",
            "target_key": first_evt["event_id"],
            "payload": {"title": "经典之夜"},
        },
    ).json()
    assert any(e["title"] == "经典之夜" and e["is_user_edited"] for e in renamed["events"])

    # Split first event in half -> total events increases by 1
    mid_ts = (first_evt["start_ts_ms"] + first_evt["end_ts_ms"]) // 2
    after_split = client.post(
        f"/api/datasets/{ds_id}/events/overrides",
        json={
            "action": "split",
            "target_key": first_evt["event_id"],
            "payload": {"split_ts_ms": mid_ts},
        },
    ).json()
    assert len(after_split["events"]) == len(ev_data["events"]) + 1

    # Merge two events -> count decreases by 1
    e_a, e_b = after_split["events"][0]["event_id"], second_evt["event_id"]
    if e_a == e_b:
        e_b = after_split["events"][1]["event_id"]
    after_merge = client.post(
        f"/api/datasets/{ds_id}/events/overrides",
        json={
            "action": "merge",
            "target_key": e_a,
            "payload": {"other_event_id": e_b, "title": "合并大事件"},
        },
    ).json()
    assert len(after_merge["events"]) == len(after_split["events"]) - 1
    assert any(e["title"] == "合并大事件" for e in after_merge["events"])

    # 2. Propagation timelines: spam excluded, revival & first_distinct_follower accurate
    tl_resp = client.get(f"/api/datasets/{ds_id}/timelines")
    assert tl_resp.status_code == 200
    assert canary not in tl_resp.text
    tl = tl_resp.json()
    assert "原创者" in tl["disclaimer"] and "绝不推断" in tl["disclaimer"]
    meme_map = {m["item_key"]: m for m in tl["memes"]}
    assert "神梗起飞" in meme_map
    assert "单人独角戏" not in meme_map
    assert meme_map["神梗起飞"]["revived"] is True
    assert meme_map["神梗起飞"]["first_observed_member_key"] == "uid:u2"
    assert meme_map["神梗起飞"]["first_distinct_follower_member_key"] == "uid:u3"

    st_map = {s["item_key"]: s for s in tl["stickers"]}
    assert "aaaa1111aaaa1111" in st_map
    assert "9999888877776666" not in st_map
    assert tl["single_user_spam_excluded"]["sticker"] >= 1

    # 3. Highlight candidate pool scoring & pin linkage
    hl_resp = client.get(f"/api/datasets/{ds_id}/highlights/candidates")
    assert hl_resp.status_code == 200
    assert canary not in hl_resp.text
    hl = hl_resp.json()
    assert hl["availability"] == AvailabilityStatus.OK.value
    top_hl = hl["candidates"][0]
    assert top_hl["score"] > 0
    assert len(top_hl["trigger_reasons"]) >= 1
    assert top_hl["is_pinned"] is False

    # Pin top highlight -> reflected in subsequent highlight pool fetch
    client.post(
        f"/api/datasets/{ds_id}/pins",
        json={
            "source_type": "highlight_candidate",
            "title": top_hl["title"],
            "summary": "测试钉选",
            "start_ts_ms": top_hl["start_ts_ms"],
            "end_ts_ms": top_hl["end_ts_ms"],
            "anchor_msg_id": top_hl["anchor_msg_id"],
            "msg_ids": top_hl["sample_msg_ids"],
            "metadata_json": {"candidate_id": top_hl["candidate_id"]},
        },
    )
    hl_after = client.get(f"/api/datasets/{ds_id}/highlights/candidates").json()
    assert hl_after["candidates"][0]["is_pinned"] is True


def test_rhythm_segmentation_and_behavior_four_letter_card_gates_and_ties(tmp_path: Path) -> None:
    """Verify segmentation (<30d gated, >=30d splits quiet/burst) & 4-letter card gates + ties."""
    # 1. Segmentation < 30 days -> INSUFFICIENT_SAMPLE
    short_cal = [{"date": f"2026-01-{d:02d}", "count": 20} for d in range(1, 20)]
    seg_short = detect_rhythm_segments(short_cal)
    assert seg_short.availability == AvailabilityStatus.INSUFFICIENT_SAMPLE

    # 2. Segmentation 45 days: 15d steady (20), 15d quiet (2), 15d revival/burst (60)
    long_cal = (
        [{"date": f"2026-01-{d:02d}", "count": 20} for d in range(1, 16)]
        + [{"date": f"2026-01-{d:02d}", "count": 2} for d in range(16, 31)]
        + [{"date": f"2026-02-{d:02d}", "count": 60} for d in range(1, 16)]
    )
    seg_long = detect_rhythm_segments(long_cal)
    assert seg_long.availability == AvailabilityStatus.OK
    assert len(seg_long.segments) >= 2
    labels = [s.label for s in seg_long.segments]
    assert "quiet" in labels
    assert "revival" in labels or "burst" in labels

    # 3. Behavior 4-letter card: 5 members with >=30 msgs each, with exact median tie!
    senders = [make_sender(f"u{i}", uin=str(500 + i), group_card=f"成员{i}") for i in range(5)]
    t0 = 1767225600000
    msgs = []
    seq = 1
    # Identical daily density for members 1 & 2 to force exact median tie on EI axis
    day_counts_per_member = [30, 30, 30, 30, 30]
    for m_idx, sender in enumerate(senders):
        for j in range(day_counts_per_member[m_idx]):
            day_off = (j % (m_idx + 1)) * 86_400_000
            msgs.append(
                make_message(
                    f"c{seq}",
                    seq=str(seq),
                    ts_ms=t0 + day_off + j * 1000,
                    sender=sender,
                    elements=[
                        {"type": "text", "data": {"text": f"话题词{m_idx}_{j % (m_idx + 2)}"}}
                    ],
                )
            )
            seq += 1

    exp = write_chunked_export(tmp_path / "card_exp", msgs)
    app = create_app(AppConfig(data_dir=tmp_path / "card_db"))
    c = app.state.container
    ds_id = c.import_service.import_source(str(exp)).dataset.dataset_id

    ev_play, _ = c.workbench_service.evaluate_metrics(ds_id, domain="play")
    card_res = ev_play["play.behavior_card"].result
    assert card_res.availability == AvailabilityStatus.OK
    assert card_res.data is not None
    assert "绝非心理人格测评" in card_res.data["disclaimer"]
    assert len(card_res.data["cards"]) == 5
    # With 5 members, the median member MUST have is_boundary_tie=True on EI axis!
    assert any(card["axes"]["EI"]["is_boundary_tie"] for card in card_res.data["cards"])

    # Also verify member trajectory swimlanes & person.twin & cross.crowds
    ev_life, _ = c.workbench_service.evaluate_metrics(ds_id, domain="life")
    assert ev_life["life.trajectory"].result.availability == AvailabilityStatus.OK
    assert len(ev_life["life.trajectory"].result.data["lanes"]) == 5

    ev_person, _ = c.workbench_service.evaluate_metrics(ds_id, domain="person")
    assert ev_person["person.twin"].result.availability == AvailabilityStatus.OK


def test_local_assets_thumbnail_backfill_security_lru_and_delete_resources(tmp_path: Path) -> None:
    """Verify safe thumbnail serving, same-MD5 backfill, traversal block, LRU eviction, & A/B."""
    s1 = make_sender("u1", uin="701", group_card="图王")
    md5_a = "aaaa111122223333"
    md5_b = "bbbb444455556666"
    md5_missing = "cccc777788889999"

    png_a = _make_png_bytes((220, 40, 40))
    png_b = _make_png_bytes((40, 40, 220))

    raw_msgs = [
        # md5_a has 2 messages: first points to missing path, second points to existing real PNG!
        make_message(
            "im1",
            seq="1",
            ts_ms=1767225601000,
            sender=s1,
            elements=[
                {
                    "type": "image",
                    "data": {
                        "md5": md5_a,
                        "subType": "sticker",
                        "localPath": "resources/images/missing_copy.png",
                    },
                }
            ],
        ),
        make_message(
            "im2",
            seq="2",
            ts_ms=1767225602000,
            sender=s1,
            elements=[
                {
                    "type": "image",
                    "data": {
                        "md5": md5_a,
                        "subType": "sticker",
                        "localPath": "resources/images/real_a.png",
                    },
                }
            ],
        ),
        make_message(
            "im3",
            seq="3",
            ts_ms=1767225603000,
            sender=s1,
            elements=[
                {
                    "type": "image",
                    "data": {
                        "md5": md5_b,
                        "subType": "sticker",
                        "localPath": "resources/images/real_b.png",
                    },
                }
            ],
        ),
        make_message(
            "im4",
            seq="4",
            ts_ms=1767225604000,
            sender=s1,
            elements=[
                {
                    "type": "image",
                    "data": {
                        "md5": md5_missing,
                        "subType": "sticker",
                        "localPath": "resources/images/nowhere.png",
                    },
                }
            ],
        ),
    ]
    exp_dir = write_chunked_export(
        tmp_path / "asset_exp",
        raw_msgs,
        resources={"images/real_a.png": png_a, "images/real_b.png": png_b},
    )

    # Compute exact LRU budget that fits 1 rendered thumbnail and forces eviction on 2nd
    from app.storage.thumbnail_cache import BoundedThumbnailCache

    sample_thumb, _, _ = BoundedThumbnailCache._render_thumbnail(png_a, max_px=320)
    lru_budget = max(1024, int(len(sample_thumb) * 1.4))
    app = create_app(
        AppConfig(data_dir=tmp_path / "asset_db", thumbnail_cache_max_bytes=lru_budget)
    )
    c = app.state.container
    res = c.import_service.import_source(str(exp_dir))
    gid = str(res.group.group_id)
    ds_id = res.dataset.dataset_id
    client = TestClient(app)

    # 1. Path traversal / unsafe MD5 rejected with 400
    bad1 = client.get(f"/api/groups/{gid}/assets/..%2Fsecret.png")
    assert bad1.status_code == 400
    bad2 = client.get(f"/api/groups/{gid}/assets/not-a-valid-md5!")
    assert bad2.status_code == 400

    # 2. Same-MD5 backfill serves real WebP thumbnail; second hit comes from cache!
    r_a1 = client.get(f"/api/groups/{gid}/assets/{md5_a}")
    assert r_a1.status_code == 200
    assert r_a1.headers["x-thumbnail-cache"] == "MISS"
    assert r_a1.headers["content-type"] == "image/webp"
    assert str(exp_dir) not in str(r_a1.headers)

    r_a2 = client.get(f"/api/groups/{gid}/assets/{md5_a}")
    assert r_a2.status_code == 200
    assert r_a2.headers["x-thumbnail-cache"] == "HIT"

    # 3. Missing local file returns 404 JSON placeholder state (never exposes host path)
    r_miss = client.get(f"/api/groups/{gid}/assets/{md5_missing}")
    assert r_miss.status_code == 404
    assert r_miss.json()["available"] is False
    assert str(exp_dir) not in r_miss.text

    # 4. LRU eviction when cache budget exceeded + DELETE /api/cache/thumbnails
    time.sleep(0.02)
    r_b = client.get(f"/api/groups/{gid}/assets/{md5_b}")
    assert r_b.status_code == 200
    cnt, total_bytes = c.thumbnail_cache.stats()
    assert cnt == 1
    assert total_bytes <= lru_budget

    clr = client.delete("/api/cache/thumbnails")
    assert clr.status_code == 200
    assert clr.json()["removed_files"] >= 1
    assert c.thumbnail_cache.stats() == (0, 0)

    # 5. Delete resources/ -> Class-A facts & ranks 0-change, Class-B drops to 0, asset returns 404!
    ev_before, _ = c.workbench_service.evaluate_metrics(ds_id, use_cache=False)
    shutil.rmtree(exp_dir / "resources")
    ev_after, _ = c.workbench_service.evaluate_metrics(ds_id, use_cache=False)

    assert (
        ev_after["emote.overview"].result.model_dump()
        == ev_before["emote.overview"].result.model_dump()
    )
    assert (
        ev_after["media.overview"].result.model_dump()
        == ev_before["media.overview"].result.model_dump()
    )
    assert ev_after["qa.local_assets"].result.data["sticker"]["send_hit"] == 0
    assert client.get(f"/api/groups/{gid}/assets/{md5_a}").status_code == 404


def test_busy_moments_come_from_the_whole_record() -> None:
    """A long record is not represented by its first weeks, and edited moments always stay."""
    from zoneinfo import ZoneInfo

    from app.composite.events import spread_over_months

    day = 86_400_000
    start = 1_767_225_600_000  # 2026-01-01
    # January is the loudest month by far; later months have a few quieter peaks.
    rows = [(start + d * day, 9.0 - d / 100) for d in range(25)]
    rows += [(start + (40 + 30 * k) * day, 2.0) for k in range(5)]
    chosen = spread_over_months(rows, ZoneInfo("Asia/Shanghai"), limit=10)
    assert len(chosen) == 10 and chosen[0] == 0
    assert set(range(25, 30)) <= set(chosen)
