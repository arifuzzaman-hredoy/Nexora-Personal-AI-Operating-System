# mypy: ignore-errors
"""Telegram interface API (Phase 6): link management + secret webhook."""

from __future__ import annotations

import hmac
import time
from typing import Any

from fastapi import APIRouter, Header, Request, Response, status

from app.api.deps import AppSettings, CsrfProtected, CurrentUser, DbSession, audit_actor, client_ip
from app.core.errors import DependencyUnavailable
from app.modules.audit import service as audit
from app.modules.integrations import telegram_service

router = APIRouter(prefix="/integrations/telegram", tags=["telegram"])


def _link_out(link) -> dict[str, Any]:
    if link is None:
        return {"linked": False}
    return {
        "linked": link.revoked_at is None,
        "telegram_user_id": link.telegram_user_id,
        "username": link.username,
        "verified_at": link.verified_at.isoformat() if link.verified_at else None,
        "chat_id": link.chat_id,
    }


@router.post("/link-code")
async def mint_link_code(
    db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    """Mint a one-time code (shown once; send ``/link <code>`` to the bot)."""
    code, expires_at = await telegram_service.mint_link_code(db, user_id=user.id)
    await audit.record(
        db, actor_type="user", actor_id=audit_actor(user), action="telegram.link_code_created",
        outcome="allowed", target_type="telegram", target_id=str(user.id), level=2,
        meta={"expires_at": expires_at.isoformat()},
    )
    await db.commit()
    return {
        "code": code,
        "expires_at": expires_at.isoformat(),
        "instructions": "Send /link <code> to the NEXORA bot within 10 minutes.",
    }


@router.get("/link")
async def link_status(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    link = await telegram_service.get_link_for_user(db, user_id=user.id)
    return _link_out(link)


@router.delete("/link")
async def unlink(
    db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    revoked = await telegram_service.revoke_link(db, user_id=user.id)
    await audit.record(
        db, actor_type="user", actor_id=audit_actor(user), action="telegram.unlinked",
        outcome="allowed", target_type="telegram", target_id=str(user.id), level=2,
        meta={"revoked": revoked},
    )
    await db.commit()
    return {"linked": False, "revoked": revoked}


@router.post("/webhook")
async def telegram_webhook(
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    secret_header: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict[str, Any]:
    """Telegram Bot API webhook (canonical v1 path). See ``_handle_webhook``."""
    return await _handle_webhook(
        request, response, db, settings, secret_header=secret_header
    )


# Public alias for the exact URL configured in Telegram (``TELEGRAM_WEBHOOK_URL``),
# e.g. https://<host>/api/telegram/webhook. Both paths share one implementation
# and one security check; there is no second webhook surface to reason about.
alias_router = APIRouter(prefix="/api/telegram", tags=["telegram"])


@alias_router.post("/webhook")
async def telegram_webhook_public(
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    secret_header: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict[str, Any]:
    return await _handle_webhook(
        request, response, db, settings, secret_header=secret_header
    )


async def _handle_webhook(
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    *,
    secret_header: str | None,
) -> dict[str, Any]:
    """Secret-verified update handler; never session-authenticated.

    Unconfigured deployments fail closed (503) rather than accepting updates.
    """
    expected = settings.telegram_webhook_secret.get_secret_value()
    if not expected:
        raise DependencyUnavailable(
            "Telegram webhook is not configured (TELEGRAM_WEBHOOK_SECRET unset)"
        )
    if not secret_header or not hmac.compare_digest(secret_header, expected):
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return {"ok": False, "detail": "invalid webhook secret"}
    try:
        update = await request.json()
    except Exception:
        return {"ok": False, "detail": "invalid json"}
    if not isinstance(update, dict):
        return {"ok": False, "detail": "invalid update"}
    result = await telegram_service.handle_update(db, settings=settings, update=update)
    # Opportunistic ledger retention (hourly throttle; same transaction).
    retention_days = getattr(settings, "telegram_processed_retention_days", 0)
    if retention_days and retention_days > 0 and telegram_service._prune_due(time.monotonic()):
        await telegram_service.prune_processed_updates(db, retention_days=retention_days)
    await audit.record(
        db, actor_type="system", actor_id="telegram-webhook", action="telegram.webhook",
        outcome="allowed", target_type="telegram", target_id=client_ip(request), level=1,
        meta={"linked": bool(result.get("linked")), "ignored": bool(result.get("ignored"))},
    )
    await db.commit()
    return {"ok": True, **result}
