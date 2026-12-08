"""System endpoints: health, info. No authentication for liveness only."""

from __future__ import annotations

import time

from fastapi import APIRouter, Request, Response, status

from app.api.deps import AppSettings
from app.api.schemas import DependencyStatus, HealthResponse, InfoResponse
from app.core.config import get_settings
from app.db.session import check_database

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request, response: Response, settings: AppSettings) -> HealthResponse:
    started_at: float = getattr(request.app.state, "started_at", time.monotonic())
    db_ok, server_version, vector_version = await check_database()

    dependencies: dict[str, DependencyStatus] = {
        "database": DependencyStatus(
            status="ok" if db_ok else "error",
            detail=f"PostgreSQL {server_version}" if db_ok else "unreachable",
        ),
        "pgvector": DependencyStatus(
            status="ok" if vector_version else "missing",
            detail=f"v{vector_version}" if vector_version else "extension not installed",
        ),
    }

    healthy = db_ok and bool(vector_version)
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status="ok" if healthy else "degraded",
        version=settings.version,
        environment=settings.env,
        uptime_seconds=round(time.monotonic() - started_at, 3),
        dependencies=dependencies,
    )


@router.get("/info", response_model=InfoResponse)
async def info(settings: AppSettings) -> InfoResponse:
    return InfoResponse(
        app_name=settings.app_name,
        version=settings.version,
        environment=settings.env,
        deployment_scope=settings.deployment_scope,
        features={
            "metrics": settings.enable_metrics,
            "local_agent": settings.enable_local_agent,
            "ai_configured": False,  # wired in Phase 3
        },
    )


@router.get("/ping", response_model=dict[str, str], include_in_schema=False)
async def ping() -> dict[str, str]:
    return {"status": "ok", "app": get_settings().app_name}
