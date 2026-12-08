"""Session lifecycle: issue, resolve, slide, revoke, re-authenticate."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.ids import token_fingerprint
from app.core.security import constant_time_equals, new_csrf_token, new_session_token
from app.db.base import utcnow
from app.modules.sessions.models import AuthSession

SLIDING_TOUCH_SECONDS = 300


async def create(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    user_agent: str | None,
    ip_hash: str | None,
) -> tuple[str, AuthSession]:
    """Create a session and return (raw_token, row). Raw token is never stored."""
    settings = get_settings()
    raw, fingerprint = new_session_token()
    now = utcnow()
    ttl = timedelta(days=settings.session_ttl_days)
    absolute = timedelta(days=settings.session_absolute_days)

    session = AuthSession(
        user_id=user_id,
        token_hash=fingerprint,
        csrf_secret=new_csrf_token(),
        user_agent=(user_agent or "")[:400] or None,
        ip_hash=ip_hash,
        created_at=now,
        last_seen_at=now,
        expires_at=now + ttl,
        absolute_expires_at=now + absolute,
    )
    db.add(session)
    await db.flush()
    return raw, session


async def resolve(db: AsyncSession, raw_token: str | None) -> AuthSession | None:
    """Return a live session for a raw token, or None.

    Applies the sliding window and absolute cap. Does not commit; the request
    dependency commits when it touches the row.
    """
    if not raw_token:
        return None
    session = await db.scalar(
        select(AuthSession).where(AuthSession.token_hash == token_fingerprint(raw_token))
    )
    if session is None or session.revoked_at is not None:
        return None

    now = utcnow()
    if session.expires_at <= now or session.absolute_expires_at <= now:
        return None

    settings = get_settings()
    ttl = timedelta(days=settings.session_ttl_days)
    if (session.expires_at - now) < (ttl / 2):
        candidate = now + ttl
        session.expires_at = min(candidate, session.absolute_expires_at)
    if (now - session.last_seen_at).total_seconds() > SLIDING_TOUCH_SECONDS:
        session.last_seen_at = now
    return session


def csrf_valid(session: AuthSession, provided: str | None) -> bool:
    return bool(provided) and constant_time_equals(session.csrf_secret, provided or "")


async def revoke(db: AsyncSession, session: AuthSession) -> None:
    session.revoked_at = utcnow()
    session.reauth_token_hash = None
    session.reauth_expires_at = None
    await db.flush()


async def revoke_all(
    db: AsyncSession, user_id: uuid.UUID, *, except_id: uuid.UUID | None = None
) -> int:
    stmt = update(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    if except_id is not None:
        stmt = stmt.where(AuthSession.id != except_id)
    result = await db.execute(stmt.values(revoked_at=utcnow()))
    return int(getattr(result, "rowcount", 0) or 0)


async def list_active(db: AsyncSession, user_id: uuid.UUID) -> list[AuthSession]:
    now = utcnow()
    result = await db.scalars(
        select(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
            AuthSession.absolute_expires_at > now,
        )
        .order_by(AuthSession.created_at.desc())
    )
    return list(result)


async def issue_reauth(db: AsyncSession, session: AuthSession) -> tuple[str, datetime]:
    """Issue a short-lived re-authentication grant bound to this session."""
    settings = get_settings()
    raw, fingerprint = new_session_token()
    expires_at = utcnow() + timedelta(seconds=settings.reauth_ttl_seconds)
    session.reauth_token_hash = fingerprint
    session.reauth_expires_at = expires_at
    await db.flush()
    return raw, expires_at


def reauth_valid(session: AuthSession, raw_token: str | None) -> bool:
    if not raw_token or session.reauth_token_hash is None or session.reauth_expires_at is None:
        return False
    if session.reauth_expires_at <= utcnow():
        return False
    return constant_time_equals(session.reauth_token_hash, token_fingerprint(raw_token))


async def purge_expired(db: AsyncSession, *, older_than_days: int = 90) -> int:
    """Delete long-dead sessions. Called by the maintenance job in Phase 8."""
    cutoff = utcnow() - timedelta(days=older_than_days)
    result = await db.execute(delete(AuthSession).where(AuthSession.expires_at < cutoff))
    return int(getattr(result, "rowcount", 0) or 0)
