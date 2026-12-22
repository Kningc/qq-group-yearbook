"""Hot words should name topics, and number memes should be sent for their own sake."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.config import AppConfig
from app.domain.entities import LexiconRule
from app.domain.enums import LexiconRuleType
from app.main import create_app
from app.nlp.lexicon_rules import compile_lexicon_rules
from app.nlp.stopwords import is_stopword
from app.nlp.tokenizer import tokenize_for_analysis
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export

DAY = 86_400_000
BASE = 1_767_225_600_000  # 2026-01-01 08:00 Asia/Shanghai


@pytest.mark.parametrize("word", ["直接", "是不是", "对于", "根据", "出来", "一次", "这把", "几天"])
def test_function_words_are_dropped(word: str) -> None:
    assert is_stopword(word)


@pytest.mark.parametrize("word", ["游戏", "模型", "实习", "晚上", "六级", "一本", "agent"])
def test_topic_words_stay(word: str) -> None:
    assert not is_stopword(word)


def test_a_merge_rule_brings_a_word_back() -> None:
    assert tokenize_for_analysis("直接开始游戏") == ["游戏"]
    rule = LexiconRule(
        rule_id="r1",
        group_id="g",
        rule_type=LexiconRuleType.MERGE,
        source_term="直接",
        created_at_ms=1,
    )
    assert tokenize_for_analysis("直接开始游戏", compile_lexicon_rules([rule])) == ["直接", "游戏"]


def _client(tmp_path: Path, texts: list[tuple[int, str, str]]) -> tuple[TestClient, str]:
    messages = [
        make_message(
            f"m{i}",
            seq=str(i + 1),
            ts_ms=BASE + day * DAY + i * 1_000,
            sender=make_sender(uid),
            elements=[{"type": "text", "data": {"text": text}}],
        )
        for i, (day, uid, text) in enumerate(texts)
    ]
    export = write_chunked_export(tmp_path / "export", messages)
    client = TestClient(create_app(AppConfig(data_dir=tmp_path / "db")))
    body = client.post("/api/imports", json={"source_path": str(export)}).json()
    return client, body["dataset"]["dataset_id"]


def test_quantities_are_not_number_memes(tmp_path: Path) -> None:
    texts = []
    for day in range(4):
        for uid in ("u1", "u2"):
            texts += [(day, uid, "充了100块"), (day, uid, "太强了666"), (day, uid, "88")]
    client, ds = _client(tmp_path, texts)
    res = client.get(f"/api/datasets/{ds}/metrics/meme").json()
    data = next(m for m in _metrics(res) if m["metric_id"] == "meme.overview")["data"]
    assert {n["number"] for n in data["numeric"]} == {"666", "88"}


def _metrics(body: dict) -> list[dict]:  # type: ignore[type-arg]
    metrics = body["metrics"]
    return list(metrics.values()) if isinstance(metrics, dict) else metrics


def test_partial_months_are_shown_with_their_days(tmp_path: Path) -> None:
    # 15 January to 20 April: two full months between two partial ones.
    texts = [(14 + d, "u1" if d % 2 else "u2", "聊天") for d in range(96)]
    client, ds = _client(tmp_path, texts)
    evo = client.get(f"/api/datasets/{ds}/network/evolution").json()
    assert evo["granularity"] == "monthly" and evo["complete_months"] == ["2026-02", "2026-03"]
    assert [(p["period"], p["covered_days"], p["is_complete"]) for p in evo["periods"]] == [
        ("2026-01", 17, False),
        ("2026-02", 28, True),
        ("2026-03", 31, True),
        ("2026-04", 20, False),
    ]


def test_a_few_days_of_a_month_are_left_out(tmp_path: Path) -> None:
    texts = [(28 + d, "u1" if d % 2 else "u2", "聊天") for d in range(65)]  # from 29 January
    client, ds = _client(tmp_path, texts)
    evo = client.get(f"/api/datasets/{ds}/network/evolution").json()
    assert [p["period"] for p in evo["periods"]] == ["2026-02", "2026-03"]
    assert evo["touched_months"][0] == "2026-01"
