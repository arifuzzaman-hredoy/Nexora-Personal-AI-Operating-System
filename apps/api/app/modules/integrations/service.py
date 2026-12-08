# mypy: ignore-errors
"""Integration framework service: connections, encrypted tokens, sync, audit."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import SecretBox
from app.core.errors import NotFound, ValidationFailed
from app.db.base import utcnow
from app.modules.audit import service as audit
from app.modules.integrations.models import IntegrationConnection, IntegrationSyncRun
from app.modules.integrations.providers.adapters import PROVIDERS, get_provider


def _crypto() -> SecretBox:
    return SecretBox.from_base64(get_settings().master_key.get_secret_value(), "integrations")


def encrypt_token(token: str, provider: str) -> bytes:
    return _crypto().encrypt_text(token, associated_data=provider.encode("utf-8"))


def decrypt_token(payload: bytes, provider: str) -> str:
    return _crypto().decrypt_text(payload, associated_data=provider.encode("utf-8"))


async def _audit(db, user_id, action, target_id, *, meta=None, outcome="allowed", level=0):
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user_id),
        action=action,
        outcome=outcome,  # type: ignore[arg-type]
        target_type="integration",
        target_id=str(target_id),
        level=level,
        meta=meta or {},
    )


async def get_connection(
    db: AsyncSession, *, user_id: uuid.UUID, provider: str, account_label: str = "default"
) -> IntegrationConnection | None:
    return await db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.user_id == user_id,
            IntegrationConnection.provider == provider,
            IntegrationConnection.account_label == account_label,
        )
    )


async def get_connected_for_provider(
    db: AsyncSession, *, user_id: uuid.UUID, provider: str
) -> IntegrationConnection | None:
    rows = list(
        (
            await db.scalars(
                select(IntegrationConnection).where(
                    IntegrationConnection.user_id == user_id,
                    IntegrationConnection.provider == provider,
                )
            )
        ).all()
    )
    for row in rows:
        if row.status == "connected":
            return row
    return rows[0] if rows else None


async def list_connections(db: AsyncSession, *, user_id: uuid.UUID) -> list[IntegrationConnection]:
    return list(
        (
            await db.scalars(
                select(IntegrationConnection).where(IntegrationConnection.user_id == user_id)
            )
        ).all()
    )


def public_connection(row: IntegrationConnection) -> dict[str, Any]:
    """Owner-safe projection: no token material, ever."""
    return {
        "id": str(row.id),
        "user_id": str(row.user_id),
        "provider": row.provider,
        "account_label": row.account_label,
        "status": row.status,
        "auth_strategy": row.auth_strategy,
        "scopes": row.scopes or [],
        "granted_scopes": row.granted_scopes or [],
        "has_access_token": row.token_enc is not None,
        "has_refresh_token": row.refresh_token_enc is not None,
        "token_expires_at": row.token_expires_at.isoformat() if row.token_expires_at else None,
        "account_email": row.account_email,
        "account_name": row.account_name,
        "last_health_check_at": row.last_health_check_at.isoformat()
        if row.last_health_check_at
        else None,
        "last_health_status": row.last_health_status,
        "last_error": row.last_error,
        "sync_state": row.sync_state or {},
        "sync_cursor": row.sync_cursor,
        "synced_at": row.synced_at.isoformat() if row.synced_at else None,
        "metadata": row.meta or {},
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "note": "Secrets are encrypted at rest and never returned; configure credentials on authenticated Settings pages.",  # noqa: E501
    }


async def providers_catalog(db: AsyncSession, *, user_id: uuid.UUID) -> list[dict[str, Any]]:
    connections = await list_connections(db, user_id=user_id)
    by_provider: dict[str, IntegrationConnection] = {}
    for connection in connections:
        if connection.provider not in by_provider or connection.status == "connected":
            by_provider[connection.provider] = connection
    catalog = []
    for name, provider in sorted(PROVIDERS.items()):
        descriptor = provider.descriptor
        connection = by_provider.get(name)
        catalog.append(
            {
                "name": name,
                "display_name": descriptor.display_name,
                "auth_strategy": descriptor.auth_strategy,
                "available_scopes": list(descriptor.available_scopes),
                "read_scopes": list(descriptor.read_scopes),
                "write_scopes": list(descriptor.write_scopes),
                "write_operations_require_approval": True,
                "read_only_first": True,
                "homepage": descriptor.homepage,
                "notes": descriptor.notes,
                "connection": public_connection(connection) if connection else None,
                "status": connection.status if connection else "disconnected",
            }
        )
    return catalog


async def connect_with_credentials(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    provider: str,
    account_label: str = "default",
    access_token: str | None = None,
    refresh_token: str | None = None,
    token_expires_at: datetime | None = None,
    scopes: list[str] | None = None,
    account_email: str | None = None,
    account_name: str | None = None,
    mock: bool = False,
) -> IntegrationConnection:
    """Securely store credentials (encrypted). Never returns secrets; never chat."""
    provider_obj = get_provider(provider)
    descriptor = provider_obj.descriptor
    if scopes:
        allowed = set(descriptor.available_scopes)
        unknown = [scope for scope in scopes if scope not in allowed]
        if unknown:
            raise ValidationFailed(f"unknown scopes for {provider}: {', '.join(unknown)}")
    row = await get_connection(db, user_id=user_id, provider=provider, account_label=account_label)
    if row is None:
        row = IntegrationConnection(
            user_id=user_id, provider=provider, account_label=account_label or "default"
        )
        db.add(row)
        await db.flush()
    row.auth_strategy = descriptor.auth_strategy if not mock else "mock"
    row.scopes = scopes or list(descriptor.read_scopes)
    row.granted_scopes = row.scopes
    row.token_enc = encrypt_token(access_token, provider) if access_token else row.token_enc
    row.refresh_token_enc = (
        encrypt_token(refresh_token, provider) if refresh_token else row.refresh_token_enc
    )
    row.token_expires_at = token_expires_at
    row.account_email = account_email
    row.account_name = account_name
    row.status = (
        "connected" if (access_token or mock or descriptor.auth_strategy == "none") else "pending"
    )
    if mock:
        row.status = "mocked"
    row.last_error = None
    await db.flush()
    await _audit(
        db,
        user_id,
        f"integration.{provider}.connected",
        row.id,
        meta={"provider": provider, "scopes": row.scopes, "mock": mock},
        level=1,
    )
    return row


async def disconnect(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    provider: str,
    account_label: str = "default",
    revoke: bool = True,
) -> None:
    row = await get_connection(db, user_id=user_id, provider=provider, account_label=account_label)
    if row is None:
        # Also accept disconnect by connection id-style provider only.
        rows = list(
            (
                await db.scalars(
                    select(IntegrationConnection).where(
                        IntegrationConnection.user_id == user_id,
                        IntegrationConnection.provider == provider,
                    )
                )
            ).all()
        )
        row = rows[0] if rows else None
    if row is None:
        raise NotFound("integration connection not found")
    revoked = False
    if revoke:
        try:
            provider_obj = get_provider(provider)
            revoked = await provider_obj.revoke(row)
        except Exception:
            revoked = False
    # Wipe encrypted material.
    row.token_enc = None
    row.refresh_token_enc = None
    row.token_expires_at = None
    row.status = "revoked" if revoked else "disconnected"
    row.sync_cursor = None
    row.sync_state = {}
    await db.flush()
    await _audit(
        db,
        user_id,
        f"integration.{provider}.disconnected",
        row.id,
        meta={"provider": provider, "revoked": revoked},
        level=1,
    )


async def health_check(
    db: AsyncSession, *, user_id: uuid.UUID, provider: str, account_label: str = "default"
) -> dict[str, Any]:
    provider_obj = get_provider(provider)
    connection = await get_connection(
        db, user_id=user_id, provider=provider, account_label=account_label
    )
    if connection is None:
        connection = await get_connected_for_provider(db, user_id=user_id, provider=provider)
    result = await provider_obj.health_check(connection)
    if connection is not None:
        connection.last_health_check_at = utcnow()
        connection.last_health_status = result.status
        connection.last_error = result.detail if result.status == "error" else connection.last_error
        await db.flush()
    await _audit(
        db,
        user_id,
        f"integration.{provider}.health_check",
        connection.id if connection else provider,
        meta={"status": result.status},
    )
    return {
        "provider": provider,
        "status": result.status,
        "detail": result.detail,
        "rate_limited": result.rate_limited,
        "retry_after_seconds": result.retry_after_seconds,
        "checked_at": result.checked_at or utcnow().isoformat(),
    }


async def sync_read_only(
    db: AsyncSession, *, user_id: uuid.UUID, provider: str, account_label: str = "default"
) -> dict[str, Any]:
    provider_obj = get_provider(provider)
    connection = await get_connection(
        db, user_id=user_id, provider=provider, account_label=account_label
    )
    if connection is None:
        connection = await get_connected_for_provider(db, user_id=user_id, provider=provider)
    started = utcnow()
    run = IntegrationSyncRun(
        user_id=user_id,
        connection_id=connection.id if connection else uuid.uuid4(),
        started_at=started,
        status="running",
    )
    db.add(run)
    await db.flush()
    result = await provider_obj.sync_read_only(connection)
    run.finished_at = utcnow()
    run.items_synced = result.items_synced
    run.error = "; ".join(result.errors)[:2000] if result.errors else None
    run.status = "mocked" if result.mocked else ("completed" if not result.errors else "failed")
    run.meta = {"rate_limited": result.rate_limited, "retry_after": result.retry_after_seconds}
    if connection is not None:
        connection.synced_at = utcnow()
        connection.sync_cursor = result.cursor
        connection.sync_state = {"last_items": result.items_synced, "mocked": result.mocked}
    await db.flush()
    await _audit(
        db,
        user_id,
        f"integration.{provider}.sync",
        run.id,
        meta={"status": run.status, "items": result.items_synced},
    )
    return {
        "provider": provider,
        "status": run.status,
        "items_synced": result.items_synced,
        "errors": result.errors,
        "rate_limited": result.rate_limited,
        "retry_after_seconds": result.retry_after_seconds,
        "mocked": result.mocked,
        "synced_at": run.finished_at.isoformat(),
    }


def oauth_authorization_url(
    provider: str, *, redirect_uri: str, state: str, scopes: list[str] | None = None
) -> dict[str, Any]:
    """Build an OAuth authorization URL scaffolding when client ids are configured.

    Returns an honest `pending_credentials` status otherwise. No client secrets
    are ever exposed; secrets belong in encrypted server-side configuration,
    configured on authenticated Settings pages, never in chat.
    """
    provider_obj = get_provider(provider)
    descriptor = provider_obj.descriptor
    if descriptor.auth_strategy not in {"oauth2", "oauth2_pkce"}:
        return {
            "status": "unsupported",
            "provider": provider,
            "note": f"auth strategy {descriptor.auth_strategy}",
        }
    env_prefix = provider.upper()
    client_id = os_environ(f"{env_prefix}_CLIENT_ID") or os_environ(
        f"NEXORA_{env_prefix}_CLIENT_ID"
    )
    scope_list = scopes or list(descriptor.read_scopes)
    if not client_id:
        return {
            "status": "pending_credentials",
            "provider": provider,
            "note": "No OAuth client id configured; credential configuration belongs on authenticated Settings pages.",  # noqa: E501
        }
    base_urls = {
        "google_calendar": "https://accounts.google.com/o/oauth2/v2/auth",
        "gmail": "https://accounts.google.com/o/oauth2/v2/auth",
        "google_drive": "https://accounts.google.com/o/oauth2/v2/auth",
        "github": "https://github.com/login/oauth/authorize",
        "linkedin": "https://www.linkedin.com/oauth/v2/authorization",
    }
    authorize = base_urls.get(provider, "")
    if not authorize:
        return {"status": "unsupported", "provider": provider}
    from urllib.parse import urlencode

    query = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scope_list),
        "state": state,
    }
    return {
        "status": "ready",
        "provider": provider,
        "authorization_url": f"{authorize}?{urlencode(query)}",
        "scopes": scope_list,
    }


def os_environ(name: str) -> str | None:
    import os

    return os.environ.get(name)


def env_credentials_present(provider: str) -> bool:
    return any(
        os_environ(name)
        for name in (
            f"{provider.upper()}_TOKEN",
            f"{provider.upper()}_API_TOKEN",
            f"NEXORA_{provider.upper()}_TOKEN",
        )
    )


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()
