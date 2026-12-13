"""Async engine and session management.

Pool sizing is deliberately conservative: this machine has ~15 GB usable RAM
and PostgreSQL shares it with the OS, WSL and Next.js.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger("nexora.db")

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None

# ---------------------------------------------------------------------------
# Database performance instrumentation (Phase 3.5 / Objective A2)
#
# Counters are process-local and monotonically increasing (reset only on
# restart/test reset). Statement *parameters* are never logged or summarised:
# with psycopg3 the statement text contains placeholders (%s), so logging a
# truncated statement cannot leak bound values such as passwords or tokens.
# ---------------------------------------------------------------------------

_DB_PERF: dict[str, float] = {
    "queries_total": 0.0,
    "queries_slow_total": 0.0,
    "errors_total": 0.0,
    "query_total_ms": 0.0,
    "query_max_ms": 0.0,
    "transactions_total": 0.0,
    "transactions_error_total": 0.0,
    "transaction_total_ms": 0.0,
    "transaction_max_ms": 0.0,
    "pool_checkouts_total": 0.0,
    "pool_hold_total_ms": 0.0,
    "pool_hold_max_ms": 0.0,
}
_POOL_CHECKOUT_AT: dict[int, float] = {}


def get_db_perf_stats() -> dict[str, float]:
    """Snapshot of DB instrumentation counters (safe to expose as metrics)."""
    return dict(_DB_PERF)


def reset_db_perf_stats() -> None:
    """Reset counters (tests only; also clears pool checkout stamps)."""
    for key in _DB_PERF:
        _DB_PERF[key] = 0.0
    _POOL_CHECKOUT_AT.clear()


def summarize_statement(statement: str, *, limit: int = 300) -> str:
    """One-line, length-capped statement summary. Never includes parameters."""
    text_one_line = " ".join((statement or "").split())
    return text_one_line[:limit]


def record_query(duration_ms: float, statement: str, *, threshold_ms: float) -> bool:
    """Record one executed statement. Returns True when it counted as slow."""
    _DB_PERF["queries_total"] += 1
    _DB_PERF["query_total_ms"] += duration_ms
    if duration_ms > _DB_PERF["query_max_ms"]:
        _DB_PERF["query_max_ms"] = duration_ms
    is_slow = threshold_ms > 0 and duration_ms >= threshold_ms
    if is_slow:
        _DB_PERF["queries_slow_total"] += 1
        logger.warning(
            "db_slow_query",
            duration_ms=round(duration_ms, 2),
            statement=summarize_statement(statement),
        )
    return is_slow


def record_transaction(duration_ms: float, *, error: bool, threshold_ms: float) -> None:
    _DB_PERF["transactions_total"] += 1
    _DB_PERF["transaction_total_ms"] += duration_ms
    if duration_ms > _DB_PERF["transaction_max_ms"]:
        _DB_PERF["transaction_max_ms"] = duration_ms
    if error:
        _DB_PERF["transactions_error_total"] += 1
    if threshold_ms > 0 and duration_ms >= threshold_ms:
        logger.warning(
            "db_slow_transaction",
            duration_ms=round(duration_ms, 2),
            error=error,
        )


def _before_cursor_execute(
    conn: Any, cursor: Any, statement: Any, parameters: Any, context: Any, executemany: Any
) -> None:
    conn.info["_nexora_query_start"] = time.perf_counter()


def _after_cursor_execute(
    conn: Any, cursor: Any, statement: Any, parameters: Any, context: Any, executemany: Any
) -> None:
    started_at = conn.info.pop("_nexora_query_start", None)
    if started_at is None:
        return
    duration_ms = (time.perf_counter() - started_at) * 1000
    record_query(duration_ms, statement, threshold_ms=get_settings().db_slow_query_ms)


def _handle_db_error(context: Any) -> None:
    _DB_PERF["errors_total"] += 1
    error = getattr(context, "error", None)
    logger.warning("db_error", error=type(error).__name__ if error is not None else "unknown")


def _on_pool_checkout(dbapi_connection: Any, record: Any, proxy: Any) -> None:
    _POOL_CHECKOUT_AT[id(dbapi_connection)] = time.perf_counter()
    _DB_PERF["pool_checkouts_total"] += 1


def _on_pool_checkin(dbapi_connection: Any, record: Any) -> None:
    started_at = _POOL_CHECKOUT_AT.pop(id(dbapi_connection), None)
    if started_at is None:
        return
    hold_ms = (time.perf_counter() - started_at) * 1000
    _DB_PERF["pool_hold_total_ms"] += hold_ms
    if hold_ms > _DB_PERF["pool_hold_max_ms"]:
        _DB_PERF["pool_hold_max_ms"] = hold_ms


def build_engine(settings: Settings) -> AsyncEngine:
    common: dict[str, Any] = {
        "pool_pre_ping": True,
        "echo": False,
        # Fail fast instead of hanging the health endpoint for 30s.
        # Pin the session timezone so timestamps round-trip predictably.
        "connect_args": {"connect_timeout": 5, "options": "-c timezone=UTC"},
    }
    if settings.db_pool_mode == "null":
        from sqlalchemy.pool import NullPool

        engine = create_async_engine(
            settings.effective_database_url,
            poolclass=NullPool,
            **common,
        )
    else:
        engine = create_async_engine(
            settings.effective_database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            # Recycle well inside the Neon pooler's idle lifetime so a stale
            # server-side-closed socket is never handed to a request
            # (pool_pre_ping already guards, this keeps churn low).
            pool_recycle=300,
            **common,
        )
    _attach_perf_listeners(engine, settings)
    return engine


def _attach_perf_listeners(engine: AsyncEngine, settings: Settings) -> None:
    """Attach query/transaction/pool listeners; never break engine creation."""
    try:
        sync_engine = engine.sync_engine
        event.listen(sync_engine, "before_cursor_execute", _before_cursor_execute)
        event.listen(sync_engine, "after_cursor_execute", _after_cursor_execute)
        event.listen(sync_engine, "handle_error", _handle_db_error)
        # Pool checkout/checkin events exist on QueuePool (local/dev). NullPool
        # (serverless behind the Neon pooler) has no reusable pool to measure,
        # so registration is best-effort and silently skipped there.
        try:
            event.listen(sync_engine.pool, "checkout", _on_pool_checkout)
            event.listen(sync_engine.pool, "checkin", _on_pool_checkin)
        except Exception:
            logger.debug("db_pool_instrumentation_unavailable", pool_mode=settings.db_pool_mode)
    except Exception:
        logger.warning("db_perf_listeners_unavailable")


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = build_engine(get_settings())
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(), expire_on_commit=False, autoflush=False
        )
    return _session_factory


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request, rolled back on error."""
    factory = get_session_factory()
    started_at = time.perf_counter()
    errored = False
    async with factory() as session:
        try:
            yield session
        except Exception:
            errored = True
            await session.rollback()
            raise
        finally:
            record_transaction(
                (time.perf_counter() - started_at) * 1000,
                error=errored,
                threshold_ms=get_settings().db_slow_query_ms,
            )


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Explicit transaction scope for jobs and scripts."""
    factory = get_session_factory()
    started_at = time.perf_counter()
    errored = False
    async with factory() as session, session.begin():
        try:
            yield session
        except Exception:
            errored = True
            raise
        finally:
            record_transaction(
                (time.perf_counter() - started_at) * 1000,
                error=errored,
                threshold_ms=get_settings().db_slow_query_ms,
            )


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        logger.info("db_engine_disposed")
    _engine = None
    _session_factory = None


async def check_database() -> tuple[bool, str | None, str | None]:
    """Return (ok, server_version, pgvector_version) without raising."""
    try:
        async with get_engine().connect() as conn:
            version: str = (await conn.execute(text("SHOW server_version"))).scalar_one()
            vector = (
                await conn.execute(
                    text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                )
            ).scalar_one_or_none()
            return True, str(version), str(vector) if vector else None
    except Exception as exc:
        logger.warning("db_health_failed", error=type(exc).__name__)
        return False, None, None
