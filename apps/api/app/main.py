"""FastAPI application factory.

Middleware order (outermost first): request context → CORS → security headers.
Exception handlers guarantee a single error envelope and never leak internals.
"""

from __future__ import annotations

import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.ids import request_id as new_request_id
from app.core.logging import configure_logging, get_logger, request_id_var, user_id_var
from app.db.session import dispose_engine

logger = get_logger("nexora.app")

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, json_output=settings.is_production)
    app.state.started_at = time.monotonic()
    logger.info(
        "app_started",
        version=settings.version,
        environment=settings.env,
        deployment_scope=settings.deployment_scope,
    )
    scheduler_worker = None
    if settings.enable_scheduler:
        from app.modules.workflows.scheduler import SchedulerWorker

        scheduler_worker = SchedulerWorker(interval_seconds=30.0)
        await scheduler_worker.start(settings=settings)
    try:
        yield
    finally:
        if scheduler_worker is not None:
            await scheduler_worker.stop()
        await dispose_engine()
        logger.info("app_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="NEXORA API",
        version=settings.version,
        description="Personal AI Operating System — core API",
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/api/v1/openapi.json",
    )
    app.state.metrics_requests_total = 0
    app.state.metrics_by_status = {}

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "X-CSRF-Token",
            "X-Reauth-Token",
            "Idempotency-Key",
            "If-Match",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID", "Retry-After", "Idempotent-Replay"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Response:
        incoming = request.headers.get("x-request-id")
        rid = incoming if incoming and _REQUEST_ID_RE.match(incoming) else new_request_id()
        token = request_id_var.set(rid)
        started = time.perf_counter()
        try:
            response: Response = await call_next(request)
        except Exception:
            logger.exception("request_failed", method=request.method, path=request.url.path)
            raise
        finally:
            request_id_var.reset(token)
            user_id_var.set(None)

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        app.state.metrics_requests_total = int(
            getattr(app.state, "metrics_requests_total", 0)
        ) + 1
        bucket = f"{response.status_code // 100}xx"
        by_status: dict[str, int] = getattr(app.state, "metrics_by_status", {})
        by_status[bucket] = int(by_status.get(bucket, 0)) + 1
        app.state.metrics_by_status = by_status
        response.headers["X-Request-ID"] = rid
        response.headers["X-Response-Time-Ms"] = str(duration_ms)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            # Camera/mic are same-origin only for the explicit, consent-gated
            # Jarvis LIVE CAMERA / SHARE SCREEN controls (never ambient).
            "Permissions-Policy", "camera=(self), microphone=(self), geolocation=()"
        )
        response.headers.setdefault(
            "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
        )
        if settings.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )

        # Log without query strings or bodies: both can contain personal data.
        logger.info(
            "request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=duration_ms,
        )
        return response

    register_exception_handlers(app)

    @app.get("/", include_in_schema=False)
    async def root() -> JSONResponse:
        return JSONResponse(
            {
                "app": settings.app_name,
                "version": settings.version,
                "docs": None if settings.is_production else "/docs",
            }
        )

    app.include_router(api_router)
    # Exact public webhook URL configured in Telegram (see TELEGRAM_WEBHOOK_URL).
    from app.api.v1.telegram import alias_router as telegram_public_router

    app.include_router(telegram_public_router)
    return app


app = create_app()
