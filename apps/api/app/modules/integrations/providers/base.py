# mypy: ignore-errors
"""Common interface for every external ecosystem integration adapter."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.modules.integrations.models import IntegrationConnection


@dataclass(frozen=True, slots=True)
class ProviderDescriptor:
    name: str
    display_name: str
    auth_strategy: str
    available_scopes: tuple[str, ...]
    read_scopes: tuple[str, ...] = ()
    write_scopes: tuple[str, ...] = ()
    homepage: str = ""
    notes: str = ""


@dataclass(slots=True)
class HealthStatus:
    status: str  # ok | error | mocked | unavailable | disconnected
    detail: str = ""
    rate_limited: bool = False
    retry_after_seconds: float | None = None
    checked_at: str | None = None


@dataclass(slots=True)
class SyncResult:
    items_synced: int = 0
    cursor: str | None = None
    errors: list[str] = field(default_factory=list)
    rate_limited: bool = False
    retry_after_seconds: float | None = None
    mocked: bool = False


class RateLimitError(Exception):
    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class IntegrationProvider(Protocol):
    descriptor: ProviderDescriptor

    async def health_check(self, connection: IntegrationConnection | None) -> HealthStatus: ...

    async def sync_read_only(self, connection: IntegrationConnection | None) -> SyncResult: ...

    async def revoke(self, connection: IntegrationConnection) -> bool: ...


async def with_rate_limit_retry(operation, *, max_retries: int = 3, base_delay: float = 0.05):
    """Bounded retry honoring server-provided Retry-After; no infinite loops."""
    attempt = 0
    while True:
        try:
            return await operation()
        except RateLimitError as exc:
            if attempt >= max_retries:
                raise
            delay = exc.retry_after if exc.retry_after is not None else base_delay * (2**attempt)
            await asyncio.sleep(min(float(delay), 5.0))
            attempt += 1


def connection_metadata(connection: IntegrationConnection | None) -> dict[str, Any]:
    if connection is None:
        return {"connected": False}
    return {
        "connected": connection.status == "connected",
        "status": connection.status,
        "account_label": connection.account_label,
        "scopes": connection.scopes or [],
        "granted_scopes": connection.granted_scopes or [],
        "last_health_status": connection.last_health_status,
        "last_error": connection.last_error,
        "synced_at": connection.synced_at.isoformat() if connection.synced_at else None,
    }
