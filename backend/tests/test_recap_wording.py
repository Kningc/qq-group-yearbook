"""Report copy is written for group members: plain dates, no jargon, old defaults refreshed."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from app.recap.planner import classify_period_adaptation
from app.recap.wording import event_title, hour_text, period_text

from tests.test_recap_studio import _build_synthetic_export, _create_client

JARGON = re.compile(
    r"漏斗|口径|自然日|活跃日|Log-Odds|Unicode|z=|词项|贴纸|指纹|快照"
    r"|语料|样本|社群|三角|测评|Top \d"
)


@pytest.mark.parametrize(
    ("hour", "text"),
    [(0, "凌晨 0 点"), (8, "早上 8 点"), (11, "上午 11 点"), (12, "中午 12 点"), (21, "晚上 9 点")],
)
def test_hours_read_like_speech(hour: int, text: str) -> None:
    assert hour_text(hour) == text


def test_period_and_event_wording() -> None:
    assert period_text("2026-01-01", "2026-04-10", 100, 91) == (
        "2026 年 1 月 1 日 – 4 月 10 日，共 100 天，其中 91 天有人说话"
    )
    assert "2027 年 1 月 2 日" in period_text("2026-12-01", "2027-01-02", 33, 30)
    assert period_text(None, None, 0, 0) == "这段时间没有聊天记录"
    assert event_title("热议事件：火锅 / 排队") == "聊起火锅、排队"
    assert event_title("经典之夜") == "经典之夜"
    assert classify_period_adaptation(100, 2).period_badge == "阶段回顾"


def test_report_has_no_jargon_and_old_defaults_are_refreshed(tmp_path: Path) -> None:
    client = _create_client(tmp_path)
    export, _ = _build_synthetic_export(tmp_path / "exp", span_days=100)
    ds_id = client.post("/api/imports", json={"source_path": str(export)}).json()["dataset"][
        "dataset_id"
    ]
    plan = client.post(f"/api/datasets/{ds_id}/plans", json={}).json()
    url = f"/api/datasets/{ds_id}/plans/{plan['plan_id']}"

    bundle = client.get(f"/api/plans/{plan['plan_id']}/preview").json()["bundle"]
    shown = json.dumps([bundle["cards"], bundle["personalBundles"]], ensure_ascii=False)
    assert not JARGON.search(shown)

    mods = plan["modules"]
    overview = next(m for m in mods if m["id"] == "group-overview")
    overview.update(title="我自己起的标题", subtitle="六层计数漏斗、活跃人数与双口径日均")
    client.put(
        url,
        json={
            "title": "合成群 · 阶段 / 季度回顾",
            "subtitle": "2026-01-01 至 2026-04-10 · 100 天阶段纪实",
            "epilogue": "以上数据完全由本地离线记录统计生成，"
            "记录了 合成群 在这段时间里的共同回响。",
            "modules": mods,
        },
    )
    fresh = client.get(f"/api/plans/{plan['plan_id']}").json()
    assert fresh["title"] == "合成群 · 阶段回顾"
    assert fresh["subtitle"] == "100 天里，我们在群里说过的话"
    assert fresh["epilogue"] == "谢谢每一位在合成群说过话的人，我们接着聊。"
    kept = next(m for m in fresh["modules"] if m["id"] == "group-overview")
    assert kept["title"] == "我自己起的标题"
    assert kept["subtitle"] == "消息、人数，还有最能聊的群友"
