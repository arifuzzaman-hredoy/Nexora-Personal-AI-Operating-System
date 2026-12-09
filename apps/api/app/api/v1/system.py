"""System endpoints: health, info. No authentication for liveness only."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import PlainTextResponse

from app.api.deps import AppSettings, CurrentUser
from app.api.schemas import (
    DependencyStatus,
    HealthResponse,
    InfoResponse,
    ReadinessResponse,
)
from app.core.config import get_settings
from app.db.session import check_database, get_db_perf_stats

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


def _expected_head() -> str | None:
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        config = Config("alembic.ini")
        config.set_main_option("script_location", "alembic")
        return ScriptDirectory.from_config(config).get_current_head()
    except Exception:
        return None


@router.get("/readiness", response_model=ReadinessResponse)
async def readiness(request: Request, settings: AppSettings) -> ReadinessResponse:
    """Release gate: DB reachable + pgvector present + migrations at head."""
    started_at: float = getattr(request.app.state, "started_at", time.monotonic())
    db_ok, server_version, vector_version = await check_database()
    migration_version: str | None = None
    try:
        from sqlalchemy import text

        from app.db.session import get_session_factory

        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
            ).first()
            migration_version = row[0] if row else None
    except Exception:
        migration_version = None
    expected = _expected_head()
    migrated = migration_version is not None and (
        expected is None or migration_version == expected
    )
    ready = db_ok and bool(vector_version) and migrated
    return ReadinessResponse(
        ready=ready,
        version=settings.version,
        environment=settings.env,
        uptime_seconds=round(time.monotonic() - started_at, 3),
        database_primary=settings.database_primary,
        neon_configured=settings.is_neon_database,
        free_only=settings.ai_free_only,
        migration_version=migration_version,
        expected_head=expected,
        dependencies={
            "database": DependencyStatus(
                status="ok" if db_ok else "error",
                detail=f"PostgreSQL {server_version}" if db_ok else "unreachable",
            ),
            "pgvector": DependencyStatus(
                status="ok" if vector_version else "missing",
                detail=f"v{vector_version}" if vector_version else "extension not installed",
            ),
            "migrations": DependencyStatus(
                status="ok" if migrated else "error",
                detail=migration_version or "unknown",
            ),
        },
    )


@router.get("/metrics")
async def metrics(
    request: Request, settings: AppSettings, user: CurrentUser
) -> PlainTextResponse:
    """Prometheus text metrics (owner-authenticated; ENABLE_METRICS-gated)."""
    if not settings.enable_metrics:
        return PlainTextResponse(
            "# metrics disabled (set ENABLE_METRICS=true)\n", status_code=501
        )
    started_at: float = getattr(request.app.state, "started_at", time.monotonic())
    total = int(getattr(request.app.state, "metrics_requests_total", 0))
    by_status: dict[str, int] = getattr(request.app.state, "metrics_by_status", {}) or {}
    lines = [
        "# HELP nexora_up NEXORA process up (1=up).",
        "# TYPE nexora_up gauge",
        "nexora_up 1",
        "# HELP nexora_uptime_seconds Process uptime.",
        "# TYPE nexora_uptime_seconds gauge",
        f"nexora_uptime_seconds {round(time.monotonic() - started_at, 3)}",
        "# HELP nexora_http_requests_total Total HTTP requests handled.",
        "# TYPE nexora_http_requests_total counter",
        f"nexora_http_requests_total {total}",
    ]
    for bucket, count in sorted(by_status.items()):
        lines.append(f'nexora_http_requests_total{{status_class="{bucket}"}} {int(count)}')
    db_ok, _sv, vector_version = await check_database()
    lines += [
        "# HELP nexora_database_up Database reachable (1=up).",
        "# TYPE nexora_database_up gauge",
        f"nexora_database_up {1 if db_ok else 0}",
        "# HELP nexora_pgvector_up pgvector extension present (1=present).",
        "# TYPE nexora_pgvector_up gauge",
        f"nexora_pgvector_up {1 if vector_version else 0}",
        "# HELP nexora_free_only Free-only AI mode enabled (1=on).",
        "# TYPE nexora_free_only gauge",
        f"nexora_free_only {1 if settings.ai_free_only else 0}",
    ]
    # DB instrumentation (Objective A2): counters only — never parameters/data.
    db_perf = get_db_perf_stats()
    lines += [
        "# HELP nexora_db_queries_total Statements executed.",
        "# TYPE nexora_db_queries_total counter",
        f"nexora_db_queries_total {int(db_perf['queries_total'])}",
        "# HELP nexora_db_queries_slow_total Statements at/above DB_SLOW_QUERY_MS.",
        "# TYPE nexora_db_queries_slow_total counter",
        f"nexora_db_queries_slow_total {int(db_perf['queries_slow_total'])}",
        "# HELP nexora_db_errors_total Database errors observed.",
        "# TYPE nexora_db_errors_total counter",
        f"nexora_db_errors_total {int(db_perf['errors_total'])}",
        "# HELP nexora_db_query_duration_ms_total Cumulative statement time (ms).",
        "# TYPE nexora_db_query_duration_ms_total counter",
        f"nexora_db_query_duration_ms_total {round(db_perf['query_total_ms'], 2)}",
        "# HELP nexora_db_query_duration_ms_max Slowest single statement (ms).",
        "# TYPE nexora_db_query_duration_ms_max gauge",
        f"nexora_db_query_duration_ms_max {round(db_perf['query_max_ms'], 2)}",
        "# HELP nexora_db_transactions_total Request/job transactions measured.",
        "# TYPE nexora_db_transactions_total counter",
        f"nexora_db_transactions_total {int(db_perf['transactions_total'])}",
        "# HELP nexora_db_transaction_duration_ms_max Longest transaction (ms).",
        "# TYPE nexora_db_transaction_duration_ms_max gauge",
        f"nexora_db_transaction_duration_ms_max {round(db_perf['transaction_max_ms'], 2)}",
        "# HELP nexora_db_pool_checkouts_total Pool checkouts (0 on NullPool/serverless).",
        "# TYPE nexora_db_pool_checkouts_total counter",
        f"nexora_db_pool_checkouts_total {int(db_perf['pool_checkouts_total'])}",
    ]
    # AI provider latency/cost aggregates (last 24h, llm_calls ledger).
    # Aggregates only — never prompts, completions, or per-user content.
    try:
        from app.db.session import get_session_factory

        factory = get_session_factory()
        async with factory() as session:
            ai_stats = await _ai_latency_aggregates(session)
    except Exception:
        ai_stats = {"calls": 0, "avg_ms": 0.0, "p95_ms": 0.0, "cost_usd_24h": 0.0}
    lines += [
        "# HELP nexora_ai_calls_total_24h LLM calls in the last 24 hours.",
        "# TYPE nexora_ai_calls_total_24h gauge",
        f"nexora_ai_calls_total_24h {int(ai_stats['calls'])}",
        "# HELP nexora_ai_latency_ms_avg Average provider latency, last 24h (ms).",
        "# TYPE nexora_ai_latency_ms_avg gauge",
        f"nexora_ai_latency_ms_avg {round(float(ai_stats['avg_ms']), 2)}",
        "# HELP nexora_ai_latency_ms_p95 p95 provider latency, last 24h (ms).",
        "# TYPE nexora_ai_latency_ms_p95 gauge",
        f"nexora_ai_latency_ms_p95 {round(float(ai_stats['p95_ms']), 2)}",
        "# HELP nexora_ai_cost_usd_24h Recorded AI cost, last 24h (USD).",
        "# TYPE nexora_ai_cost_usd_24h gauge",
        f"nexora_ai_cost_usd_24h {round(float(ai_stats['cost_usd_24h']), 6)}",
    ]
    return PlainTextResponse("\n".join(lines) + "\n")


async def _ai_latency_aggregates(db: Any) -> dict[str, float]:
    """Last-24h LLM ledger aggregates (counts/latency/cost only, no content)."""
    from sqlalchemy import text

    row = (
        await db.execute(
            text(
                """
                SELECT COUNT(*) AS calls,
                       COALESCE(AVG(latency_ms), 0) AS avg_ms,
                       COALESCE(
                           percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms),
                           0
                       ) AS p95_ms,
                       COALESCE(SUM(cost_usd), 0) AS cost_usd
                FROM ai.llm_calls
                WHERE created_at >= now() - interval '24 hours'
                """
            )
        )
    ).first()
    if row is None:
        return {"calls": 0.0, "avg_ms": 0.0, "p95_ms": 0.0, "cost_usd_24h": 0.0}
    return {
        "calls": float(row[0] or 0),
        "avg_ms": float(row[1] or 0),
        "p95_ms": float(row[2] or 0),
        "cost_usd_24h": float(row[3] or 0),
    }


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
            "free_only": settings.ai_free_only,
            "neon": settings.is_neon_database,
        },
    )


@router.get("/ping", response_model=dict[str, str], include_in_schema=False)
async def ping() -> dict[str, str]:
    return {"status": "ok", "app": get_settings().app_name}
