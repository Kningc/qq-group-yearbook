"""Serve the API over a synthetic 100-day chat with sticker pictures and one finished report.

Usage: python frontend/e2e/seeds/studio_seed.py <work_dir> <api_port> <unused>
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

import uvicorn  # noqa: E402
from app.config import AppConfig  # noqa: E402
from app.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from tests.test_recap_studio import _build_synthetic_export  # noqa: E402


def main() -> None:
    work, api_port = Path(sys.argv[1]), int(sys.argv[2])
    app = create_app(AppConfig(data_dir=work / "data"))
    source, _ = _build_synthetic_export(work / "export", span_days=100)
    with TestClient(app) as client:
        imported = client.post("/api/imports", json={"source_path": str(source)})
        dataset_id = imported.raise_for_status().json()["dataset"]["dataset_id"]
        client.post(f"/api/datasets/{dataset_id}/plans", json={}).raise_for_status()
    uvicorn.run(app, host="127.0.0.1", port=api_port, log_level="warning")


if __name__ == "__main__":
    main()
