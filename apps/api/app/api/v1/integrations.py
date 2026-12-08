# mypy: ignore-errors
"""External ecosystem integration API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CsrfProtected, CurrentUser, DbSession, session_rate_limit
from app.modules.integrations import service
from app.modules.integrations.models import PROVIDER_NAMES

router = APIRouter(prefix="/integrations", tags=["integrations"])

_PROVIDER_PATTERN = "^(" + "|".join(PROVIDER_NAMES) + ")$"


class CredentialsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_token: str | None = Field(
        None,
        max_length=8000,
        description="Never paste secrets into chat; use this authenticated Settings API.",
    )
    refresh_token: str | None = Field(None, max_length=8000)
    token_expires_at: datetime | None = None
    account_label: str = Field("default", max_length=120)
    scopes: list[str] | None = None
    account_email: str | None = Field(None, max_length=320)
    account_name: str | None = Field(None, max_length=200)
    mock: bool = False


class ScopeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scopes: list[str]
    account_label: str = Field("default", max_length=120)


class OAuthStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    redirect_uri: str = Field(..., max_length=500)
    state: str = Field(..., max_length=300)
    scopes: list[str] | None = None
    account_label: str = Field("default", max_length=120)


@router.get("")
async def list_integrations(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    return await service.providers_catalog(db, user_id=user.id)


@router.get("/connections")
async def list_connections(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    rows = await service.list_connections(db, user_id=user.id)
    return [service.public_connection(row) for row in rows]


@router.post(
    "/{provider}/credentials", dependencies=[Depends(session_rate_limit("integration_config", 20))]
)
async def configure_credentials(
    provider: str,
    payload: CredentialsRequest,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    """Store encrypted credentials for a provider. Secrets are never returned."""
    connection = await service.connect_with_credentials(
        db,
        user_id=user.id,
        provider=provider,
        account_label=payload.account_label,
        access_token=payload.access_token,
        refresh_token=payload.refresh_token,
        token_expires_at=payload.token_expires_at,
        scopes=payload.scopes,
        account_email=payload.account_email,
        account_name=payload.account_name,
        mock=payload.mock,
    )
    await db.commit()
    return service.public_connection(connection)


@router.post("/{provider}/oauth/start")
async def oauth_start(
    provider: str,
    payload: OAuthStartRequest,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    return service.oauth_authorization_url(
        provider, redirect_uri=payload.redirect_uri, state=payload.state, scopes=payload.scopes
    )


@router.post("/{provider}/scopes")
async def update_scopes(
    provider: str, payload: ScopeUpdate, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    from app.core.errors import ValidationFailed

    connection = await service.get_connection(
        db, user_id=user.id, provider=provider, account_label=payload.account_label
    )
    if connection is None:
        from app.core.errors import NotFound

        raise NotFound("integration connection not found")
    provider_obj = service.get_provider(provider)
    allowed = set(provider_obj.descriptor.available_scopes)
    unknown = [scope for scope in payload.scopes if scope not in allowed]
    if unknown:
        raise ValidationFailed(f"unknown scopes: {', '.join(unknown)}")
    connection.scopes = payload.scopes
    await db.flush()
    from app.modules.audit import service as audit

    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user.id),
        action=f"integration.{provider}.scopes",
        outcome="allowed",
        target_type="integration",
        target_id=str(connection.id),
        level=1,
        meta={"scopes": payload.scopes},
    )
    await db.commit()
    return service.public_connection(connection)


@router.post("/{provider}/health-check")
async def check_health(
    provider: str,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
    account_label: str = "default",
) -> dict[str, Any]:
    result = await service.health_check(
        db, user_id=user.id, provider=provider, account_label=account_label
    )
    await db.commit()
    return result


@router.post("/{provider}/sync", dependencies=[Depends(session_rate_limit("integration_sync", 30))])
async def sync(
    provider: str,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
    account_label: str = "default",
) -> dict[str, Any]:
    """Read-only synchronization. No external writes occur."""
    result = await service.sync_read_only(
        db, user_id=user.id, provider=provider, account_label=account_label
    )
    await db.commit()
    return result


@router.post("/{provider}/disconnect")
async def disconnect(
    provider: str,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
    account_label: str = "default",
) -> dict[str, Any]:
    """Disconnect + revoke stored credentials; encrypted tokens are wiped."""
    await service.disconnect(db, user_id=user.id, provider=provider, account_label=account_label)
    await db.commit()
    return {
        "provider": provider,
        "status": "disconnected",
        "note": "Stored encrypted tokens were removed.",
    }


@router.get("/{provider}")
async def get_provider_connection(
    provider: str, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    connection = await service.get_connected_for_provider(db, user_id=user.id, provider=provider)
    if connection is None:
        provider_obj = service.get_provider(provider)
        return {
            "provider": provider,
            "display_name": provider_obj.descriptor.display_name,
            "status": "disconnected",
            "auth_strategy": provider_obj.descriptor.auth_strategy,
            "available_scopes": list(provider_obj.descriptor.available_scopes),
            "connection": None,
        }
    return service.public_connection(connection)
