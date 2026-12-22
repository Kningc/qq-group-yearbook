"""Seed a temporary database with synthetic groups and serve the API for the browser tests.

Usage: python frontend/e2e/seeds/compare_seed.py <work_dir> <port>
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

import uvicorn  # noqa: E402
from app.config import AppConfig  # noqa: E402
from app.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from tests.fixtures.qce_factory import (  # noqa: E402
    make_chat_info,
    make_message,
    make_sender,
    write_chunked_export,
)

DAY = 86_400_000
BASE = 1_760_025_600_000  # 2025-10-10 00:00 Asia/Shanghai
CANARY = "REMARK_CANARY_私密备注"


def _text(value: str) -> dict[str, Any]:
    return {"type": "text", "data": {"text": value}}


def _at(uid: str) -> dict[str, Any]:
    return {"type": "at", "data": {"atType": 2, "uid": uid}}


def build_messages(days: range, *, card: str, recall_first: bool = False) -> list[dict[str, Any]]:
    """Deterministic synthetic chat: msg ids depend only on day and slot, so exports overlap."""

    def who(uid: str, name: str, **kw: Any) -> dict[str, Any]:
        return make_sender(uid, group_card=name, nickname=f"{name}昵称", remark=CANARY, **kw)

    a, b, c = who("u_1", card, title=f"{card}头衔"), who("u_2", "测试乙"), who("u_3", "测试丙")
    d = who("u_4", "测试丁")
    out: list[dict[str, Any]] = []
    for day in days:
        first = day < 30
        plan = [
            (9, a, [_text("今天继续讨论火锅安排" if first else "晚上一起露营")]),
            (12, b if first else d, [_at("u_1"), _text("火锅可以的" if first else "露营带帐篷")]),
            (20, a, [_at("u_3"), _text("到时候见")]),
            (22, c, [_text("晚上打游戏")]),
        ]
        for slot, (hour, sender, elements) in enumerate(plan):
            msg_id = str(10_000 + day * 10 + slot)
            recalled = recall_first and day == days.start and slot == 0
            out.append(
                make_message(
                    msg_id,
                    seq=msg_id,
                    ts_ms=BASE + day * DAY + hour * 3_600_000,
                    sender=sender,
                    elements=[] if recalled else elements,
                    recalled=recalled,
                )
            )
    return out


def main() -> None:
    work, port = Path(sys.argv[1]), int(sys.argv[2])
    app = create_app(AppConfig(data_dir=work / "db"))
    exports = [
        ("export_20251201_120000", "1", "合成测试群", range(0, 45), "旧名片", False),
        ("export_20251220_120000", "1", "合成测试群", range(15, 60), "新名片", True),
        ("export_20251221_120000", "2", "另一个合成群", range(0, 40), "旧名片", False),
    ]
    with TestClient(app) as client:
        first_dataset = ""
        for name, peer, group, days, card, recalled in exports:
            path = write_chunked_export(
                work / name,
                build_messages(days, card=card, recall_first=recalled),
                chat_info=make_chat_info(peer_uid=peer, name=group),
            )
            res = client.post("/api/imports", json={"source_path": str(path)})
            res.raise_for_status()
            first_dataset = first_dataset or res.json()["dataset"]["dataset_id"]
        plan = client.post(f"/api/datasets/{first_dataset}/plans", json={"title": "冻结的报告"})
        plan.raise_for_status()
        plan_id = plan.json()["plan_id"]
        client.post(f"/api/datasets/{first_dataset}/plans/{plan_id}/freeze").raise_for_status()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
