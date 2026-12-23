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


def test_typed_mentions_of_members_are_not_words() -> None:
    lexicon = compile_lexicon_rules([], member_names=["火", "火锅", "爱吃火锅的alice", "bob"])

    def words(text: str) -> list[str]:
        return tokenize_for_analysis(text, lexicon)

    assert words("@火锅 今晚开黑") == words("今晚开黑")
    assert words("＠爱吃火锅的Alice，今晚开黑") == words("今晚开黑")
    # Without the sign it is a word, whatever somebody is called.
    assert "火锅" in words("今晚火锅")
    # Neither a longer word, an unknown name, nor an address is a mention of a member.
    assert "火锅店" in words("@火锅店 开门了")
    assert "游戏" in words("@游戏 开服了")
    assert words("写信给 me@bob.example") == tokenize_for_analysis("写信给 me@bob.example")


def test_former_names_are_dropped_everywhere_words_are_counted(tmp_path: Path) -> None:
    def message(i: int, day: int, uid: str, card: str, text: str) -> dict[str, object]:
        return make_message(
            f"m{i}",
            seq=str(i + 1),
            ts_ms=BASE + day * DAY + i * 1_000,
            sender=make_sender(uid, group_card=card),
            elements=[{"type": "text", "data": {"text": text}}],
        )

    # 甲 was called 星灯茶会 at first; others keep typing the old name.
    rows = [message(0, 0, "u1", "星灯茶会", "大家好呀")]
    for i in range(1, 61):
        uid, text = ("u2", "@星灯茶会 开始游戏") if i % 2 else ("u3", "晚上游戏见")
        rows.append(message(i, i % 5, uid, uid, text))
    rows.append(message(61, 6, "u1", "现在的名字", "星灯茶会真好玩"))
    export = write_chunked_export(tmp_path / "export", rows)
    client = TestClient(create_app(AppConfig(data_dir=tmp_path / "db")))
    ds = client.post("/api/imports", json={"source_path": str(export)}).json()["dataset"][
        "dataset_id"
    ]

    def data(domain: str, metric: str) -> dict[str, object]:
        body = client.get(f"/api/datasets/{ds}/metrics/{domain}").json()
        return next(m for m in _metrics(body) if m["metric_id"] == metric)["data"]

    cloud = {w["term"]: w["doc_freq"] for w in data("word", "word.overview")["cloud"]}
    assert cloud["游戏"] == 60
    name_words = set(tokenize_for_analysis("星灯茶会"))
    assert name_words and all(cloud.get(w, 0) <= 1 for w in name_words)
    found = data("topic", "topic.trends")
    assert "星灯茶会" not in str(found["series"] if "series" in found else found["monthly"])

    # The list behind a number holds exactly the messages the number counted.
    word = next(iter(name_words))
    evidence = client.post(
        "/api/compare/evidence",
        json={
            "dataset_id": ds,
            "start_ts_ms": 0,
            "end_ts_ms": BASE + 30 * DAY,
            "term": word,
        },
    ).json()
    assert evidence["total"] == cloud.get(word, 0)
    # Search still finds the name in the original messages.
    hits = client.get(f"/api/datasets/{ds}/search", params={"q": "星灯茶会"})
    assert hits.status_code == 200 and hits.json()["total"] == 31
