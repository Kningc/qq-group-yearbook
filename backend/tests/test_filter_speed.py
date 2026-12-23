"""Changing a filter must not repeat work: read less, compute once, and share what is alike."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import app.measure.context as measure_context
import app.storage.repos.dataset_view as dataset_view
import pytest
from app.config import AppConfig
from app.container import AppContainer, build_container
from app.domain.enums import InteractionScope
from app.domain.ids import DatasetId, MemberKey
from app.measure.context import MeasureFilter
from app.nlp import newword

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export

START = 1760000000000
ALICE = MemberKey("uid:u_a")


@pytest.fixture
def chat(tmp_path: Path) -> Iterator[tuple[AppContainer, DatasetId]]:
    people = [make_sender(uid, uin=f"1000{i}") for i, uid in enumerate(("u_a", "u_b", "u_c"))]
    messages = [
        make_message(
            f"m{i}",
            seq=str(i),
            ts_ms=START + i * 3_600_000,
            sender=people[i % 3],
            elements=[{"type": "text", "data": {"text": f"今晚一起去吃火锅第{i}回"}}],
        )
        for i in range(60)
    ]
    c = build_container(AppConfig(data_dir=tmp_path / "db"))
    exp = write_chunked_export(tmp_path / "exp", messages)
    yield c, c.import_service.import_source(str(exp)).dataset.dataset_id


def _count(monkeypatch: pytest.MonkeyPatch, module: Any, name: str) -> list[object]:
    calls: list[object] = []
    real = getattr(module, name)

    def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, spy)
    return calls


def test_a_member_filter_decodes_only_that_member(
    chat: tuple[AppContainer, DatasetId], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, ds = chat
    view = c.dataset_repo.open_view(ds)
    expected = [m for m in view.iter_messages() if m.member_key == ALICE]
    decoded = _count(monkeypatch, dataset_view, "decompress_message")
    assert list(view.iter_messages((ALICE,))) == expected
    assert len(decoded) == len(expected) == 20


def test_parallel_requests_read_messages_once_and_compute_each_metric_once(
    chat: tuple[AppContainer, DatasetId], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, ds = chat
    decoded = _count(monkeypatch, dataset_view, "decompress_message")
    filters = MeasureFilter(member_keys=(ALICE,))
    with ThreadPoolExecutor(4) as pool:
        runs = list(
            pool.map(
                lambda _: c.workbench_service.evaluate_metrics(
                    ds, metric_ids=["word.overview", "topic.trends"], filters=filters
                )[0],
                range(4),
            )
        )
    assert sum(not r["word.overview"].cache_hit for r in runs) == 1
    assert all(r["word.overview"].result == runs[0]["word.overview"].result for r in runs)
    assert len(decoded) == 20


def test_requests_with_another_interaction_scope_are_not_mixed(
    chat: tuple[AppContainer, DatasetId],
) -> None:
    c, ds = chat
    scopes = [InteractionScope.ALL, InteractionScope.HUMAN_ONLY] * 3
    with ThreadPoolExecutor(6) as pool:
        found = list(
            pool.map(
                lambda scope: c.workbench_service.evaluate_metrics(
                    ds,
                    metric_ids=["social.interactions"],
                    filters=MeasureFilter(interaction_scope=scope),
                    use_cache=False,
                )[0]["social.interactions"].result.data["scope"],
                scopes,
            )
        )
    assert found == [scope.value for scope in scopes]


def test_another_filter_reuses_the_words_of_texts_seen_before(
    chat: tuple[AppContainer, DatasetId], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, ds = chat
    c.workbench_service.evaluate_metrics(ds, metric_ids=["word.overview"])
    split = _count(monkeypatch, measure_context, "tokenize_for_analysis")
    later = MeasureFilter(start_ts_ms=START + 10 * 3_600_000)
    found, _ = c.workbench_service.evaluate_metrics(ds, metric_ids=["word.overview"], filters=later)
    assert found["word.overview"].cache_hit is False
    assert split == []


def test_one_member_cannot_yield_new_words(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [
        newword.NewWordMessageInput(f"m{i}", "a", f"d{i % 5}", i, f"第{i}次星灯茶会开始了")
        for i in range(300)
    ]
    work = _count(monkeypatch, newword, "normalize_for_search")
    result = newword.discover_new_words(rows)
    assert (result.sufficient_corpus, result.candidates, work) == (True, [], [])
