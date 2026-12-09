"""Async engine and session management.

Pool sizing is deliberately conservative: this machine has ~15 GB usable RAM
and PostgreSQL shares it with the OS, WSL and Next.js.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import text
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

        return create_async_engine(
            settings.effective_database_url,
            poolclass=NullPool,
            **common,
        )
    return create_async_engine(
        settings.effective_database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle=1800,
        **common,
    )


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
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Explicit transaction scope for jobs and scripts."""
    factory = get_session_factory()
    async with factory() as session, session.begin():
        yield session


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
