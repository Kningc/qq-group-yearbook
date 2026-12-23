"""DomainError to structured JSON HTTP response mapping."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.errors import DomainError

_LIMITS = frozenset({"ge", "gt", "le", "lt", "min_length", "max_length"})


def register_error_handlers(app: FastAPI) -> None:
    """Attach unified error handlers for all DomainError subclasses."""

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # FastAPI's default answer repeats the rejected input, which may hold an API key.
        detail = [
            {
                **{k: e[k] for k in ("type", "loc", "msg") if k in e},
                # Limits come from our own schema, so they reveal nothing about the input.
                "limits": {k: v for k, v in (e.get("ctx") or {}).items() if k in _LIMITS},
            }
            for e in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.exception_handler(DomainError)
    async def handle_domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )
