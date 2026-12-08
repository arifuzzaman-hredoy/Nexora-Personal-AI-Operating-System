"""FastAPI dependencies: session resolution, CSRF, rate limiting, client identity."""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import hmac_fingerprint
from app.core.errors import PermissionDenied, Unauthenticated
from app.core.logging import user_id_var
from app.core.rate_limit import limiter
from app.db.session import get_session
from app.modules.sessions import service as session_service
from app.modules.sessions.models import AuthSession
from app.modules.users.models import User

DbSession = Annotated[AsyncSession, Depends(get_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def client_ip(request: Request) -> str:
    """Loopback deployments do not trust proxy headers; use the socket peer."""
    return request.client.host if request.client else "unknown"


def hashed_ip(request: Request, settings: Settings) -> str:
    return hmac_fingerprint(settings.master_key.get_secret_value(), client_ip(request))


async def get_current_session(
    request: Request,
    db: DbSession,
    settings: AppSettings,
) -> AuthSession:
    raw_token = request.cookies.get(settings.session_cookie_name)
    session = await session_service.resolve(db, raw_token)
    if session is None:
        raise Unauthenticated("Authentication required")
    # Persist sliding-window touches; the route starts its own transaction after.
    await db.commit()
    return session


async def get_current_user(
    db: DbSession,
    session: Annotated[AuthSession, Depends(get_current_session)],
) -> User:
    user = await db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise Unauthenticated("Authentication required")
    user_id_var.set(str(user.id))
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentSession = Annotated[AuthSession, Depends(get_current_session)]


async def require_csrf(
    request: Request,
    session: CurrentSession,
) -> None:
    """Synchronizer-token check for every state-changing request."""
    provided = request.headers.get("x-csrf-token")
    if not session_service.csrf_valid(session, provided):
        raise PermissionDenied("Missing or invalid CSRF token", code="CSRF_FAILED")


CsrfProtected = Annotated[None, Depends(require_csrf)]


def rate_limit(bucket: str, limit: int, window: float = 60.0) -> Callable[..., Awaitable[None]]:
    """Dependency factory: per-IP sliding window for a named bucket."""

    async def _dependency(request: Request) -> None:
        await limiter.check(f"{bucket}:{client_ip(request)}", limit, window)

    _dependency.__name__ = f"rate_limit_{bucket}"
    return _dependency


def session_rate_limit(
    bucket: str, limit: int, window: float = 60.0
) -> Callable[..., Awaitable[None]]:
    """Dependency factory: per-session sliding window for authenticated actions."""

    async def _dependency(session: CurrentSession) -> None:
        await limiter.check(f"{bucket}:{session.id}", limit, window)

    _dependency.__name__ = f"session_rate_limit_{bucket}"
    return _dependency


def audit_actor(user: User) -> str:
    """Stable, non-secret actor identifier for audit rows."""
    return str(user.id)


def short_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
