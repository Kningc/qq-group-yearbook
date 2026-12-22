"""Folder browsing for the import picker: what it lists, where it may go, and who may ask."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from app.config import AppConfig
from app.domain.errors import InvalidSourceError, PathTraversalError
from app.main import create_app
from app.services.source_browser_service import SourceBrowserService
from fastapi.testclient import TestClient

from tests.fixtures.qce_factory import make_message, make_sender, write_chunked_export


def _tree(root: Path) -> Path:
    downloads = root / "Downloads"
    (downloads / "b_folder").mkdir(parents=True)
    (downloads / "a_export").mkdir()
    (downloads / "a_export" / "manifest.json").write_text("{}")
    (downloads / "chat.JSON").write_text("{}")
    (downloads / "notes.txt").write_text("private")
    (downloads / ".hidden").mkdir()
    return downloads


def test_lists_exports_folders_and_json_only(tmp_path: Path) -> None:
    downloads = _tree(tmp_path)
    browser = SourceBrowserService(home=tmp_path)
    res = browser.browse(str(downloads))
    assert [(e.name, e.kind) for e in res.entries] == [
        ("a_export", "export"),
        ("b_folder", "folder"),
        ("chat.JSON", "json"),
    ]
    assert res.parent == os.path.realpath(tmp_path) and not res.is_export
    assert browser.browse(str(downloads / "a_export")).is_export
    # A file path opens its folder, so an earlier choice can be reopened.
    assert browser.browse(str(downloads / "chat.JSON")).path == res.path


def test_home_is_the_start_and_its_folders_are_not_opened(tmp_path: Path) -> None:
    _tree(tmp_path)
    (tmp_path / "Downloads" / "manifest.json").write_text("{}")
    res = SourceBrowserService(home=tmp_path).browse()
    assert [(e.name, e.kind) for e in res.entries] == [("Downloads", "folder")]
    assert [label for label, _ in res.shortcuts] == ["主目录", "下载"]


def test_bad_paths_get_a_readable_error(tmp_path: Path) -> None:
    browser = SourceBrowserService(home=tmp_path)
    for bad in ("relative/path", str(tmp_path / "missing")):
        with pytest.raises(InvalidSourceError):
            browser.browse(bad)


def test_allowed_roots_confine_browsing(tmp_path: Path) -> None:
    downloads = _tree(tmp_path)
    (downloads / "escape").symlink_to(tmp_path)
    browser = SourceBrowserService(allowed_roots=[downloads], home=tmp_path)
    assert browser.browse().parent is None
    for outside in (tmp_path, downloads / "escape", downloads / ".." / ".."):
        with pytest.raises(PathTraversalError):
            browser.browse(str(outside))


def test_only_local_hosts_are_answered(tmp_path: Path) -> None:
    client = TestClient(create_app(AppConfig(data_dir=tmp_path / "db")))
    assert client.get("/api/imports/browse", params={"path": str(tmp_path)}).status_code == 200
    for host in ("127.0.0.1:8765", "localhost:5173"):
        assert client.get("/api/health", headers={"host": host}).status_code == 200
    for path in ("/api/imports/browse", "/api/groups"):
        assert client.get(path, headers={"host": "rebind.example"}).status_code == 400


def test_default_dataset_name_shows_group_and_dates(tmp_path: Path) -> None:
    client = TestClient(create_app(AppConfig(data_dir=tmp_path / "db")))
    day = 86_400_000
    names = []
    for n in range(2):
        messages = [
            make_message(
                f"{n}-{i}", seq=str(i), ts_ms=1_767_225_600_000 + i * day, sender=who, elements=[]
            )
            for i, who in enumerate([make_sender("u1"), make_sender("u2")])
        ]
        export = write_chunked_export(tmp_path / f"export{n}", messages)
        body = client.post("/api/imports", json={"source_path": str(export)}).json()
        names.append(body["dataset"]["name"].removeprefix(body["group"]["group_name"]))
    assert names == [" 2026-01-01 ~ 2026-01-02", " 2026-01-01 ~ 2026-01-02 (2)"]
