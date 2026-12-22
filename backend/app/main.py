"""FastAPI application assembly (defaults strictly to local 127.0.0.1 binding)."""

from __future__ import annotations

import httpx
import uvicorn
from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.error_handlers import register_error_handlers
from app.api.routers import (
    ai,
    compare,
    datasets,
    events_media,
    groups,
    history,
    imports,
    jobs,
    lexicon_memory,
    network,
    studio,
    vlm,
    workbench,
)
from app.api.schemas.dto import HealthResponse
from app.config import AppConfig
from app.container import build_container

LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "testserver"}


def create_app(
    config: AppConfig | None = None, *, ai_transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    """Create a fully wired FastAPI application without global mutable state."""
    effective_config = config or AppConfig()
    config_host = effective_config.host
    container = build_container(effective_config, ai_transport=ai_transport)

    app = FastAPI(
        title="QQ Group Yearbook API",
        version="0.1.0",
        description="Local-first QQ group chat analytics backend (QCE JSON only).",
    )
    app.state.container = container
    register_error_handlers(app)
    # A web page can point its own domain at 127.0.0.1 and then read local data as same-origin.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=sorted(LOCAL_HOSTS | {config_host}))

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            ai_enabled=container.ai_config_service.is_enabled(),
            host_binding=effective_config.host,
        )

    app.include_router(imports.router)
    app.include_router(groups.router)
    app.include_router(datasets.router)
    app.include_router(workbench.router)
    app.include_router(lexicon_memory.router)
    app.include_router(network.router)
    app.include_router(events_media.router)
    app.include_router(studio.router)
    app.include_router(history.router)
    app.include_router(compare.router)
    app.include_router(ai.router)
    app.include_router(vlm.router)
    app.include_router(jobs.router)

    return app


def run_server() -> None:
    """Launch local-only Uvicorn server on 127.0.0.1."""
    cfg = AppConfig()
    uvicorn.run(create_app(cfg), host=cfg.host, port=cfg.port)


if __name__ == "__main__":
    run_server()
