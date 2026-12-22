"""Serve the API over a synthetic chat plus a local OpenAI-compatible stub for the browser tests.

Usage: python frontend/e2e/seeds/ai_seed.py <work_dir> <api_port> <llm_port>
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from app.config import AppConfig  # noqa: E402
from app.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from tests.fixtures.ai_stub import SECRETS, StubLlm, build_ai_chat  # noqa: E402


def serve_llm(port: int, log: Path) -> None:
    """Real HTTP on loopback, so the production transport is exercised end to end."""
    stub = StubLlm()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            text = body.decode()
            leaked = [s for s in SECRETS if s in text]
            answer = stub._handle(httpx.Request("POST", "http://stub/v1", content=body))
            with log.open("a") as out:
                auth = self.headers.get("Authorization", "")
                out.write(json.dumps({"leaked": leaked, "auth": bool(auth)}) + "\n")
            self.send_response(answer.status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer.content)))
            self.end_headers()
            self.wfile.write(answer.content)

        def log_message(self, *_args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def main() -> None:
    work, api_port, llm_port = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    app = create_app(AppConfig(data_dir=work / "data"))
    source = build_ai_chat(work / "export")
    with TestClient(app) as client:
        client.post("/api/imports", json={"source_path": str(source)}).raise_for_status()
    serve_llm(llm_port, work / "llm.jsonl")
    uvicorn.run(app, host="127.0.0.1", port=api_port, log_level="warning")


if __name__ == "__main__":
    main()
