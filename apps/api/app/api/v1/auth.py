"""Authentication, session management, and second-factor endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AppSettings,
    CsrfProtected,
    CurrentSession,
    CurrentUser,
    DbSession,
    audit_actor,
    client_ip,
    hashed_ip,
    rate_limit,
)
from app.api.schemas import (
    LoginRequest,
    LoginResponse,
    PasswordChangeRequest,
    ReauthRequest,
    ReauthResponse,
    SessionInfo,
    SessionResponse,
    SetupStatusResponse,
    TotpCodeRequest,
    TotpSetupResponse,
    TotpStatusResponse,
    UserOut,
)
from app.core.crypto import SecretBox
from app.core.errors import Conflict, Unauthenticated, ValidationFailed
from app.core.logging import get_logger
from app.core.security import (
    generate_totp_secret,
    totp_provisioning_uri,
    verify_password,
    verify_totp,
)
from app.modules.audit import service as audit
from app.modules.sessions import service as session_service
from app.modules.sessions.models import AuthSession
from app.modules.settings.models import UserSettings
from app.modules.users import service as user_service
from app.modules.users.models import User

logger = get_logger("nexora.auth")
router = APIRouter(prefix="/auth", tags=["auth"])

LoginRateLimit = Annotated[None, Depends(rate_limit("auth.login", 5))]
BootstrapRateLimit = Annotated[None, Depends(rate_limit("auth.bootstrap", 3))]
ReauthRateLimit = Annotated[None, Depends(rate_limit("auth.reauth", 5))]


def _totp_box(settings: AppSettings) -> SecretBox:
    return SecretBox.from_base64(settings.master_key.get_secret_value(), "totp")


def _set_session_cookie(response: Response, settings: AppSettings, raw_token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_days * 24 * 3600,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response, settings: AppSettings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )


async def _user_settings(db: AsyncSession, user_id: uuid.UUID) -> UserSettings:
    settings = await db.get(UserSettings, user_id)
    if settings is None:  # defensive: created with the user
        settings = UserSettings(user_id=user_id)
        db.add(settings)
        await db.flush()
    return settings


async def _verify_second_factor(
    user: User, settings: AppSettings, code: str | None
) -> bool:
    if not user.totp_enabled:
        return True
    if not code or user.totp_secret_enc is None:
        return False
    secret = _totp_box(settings).decrypt_text(
        user.totp_secret_enc, associated_data=str(user.id).encode()
    )
    return verify_totp(secret, code)


@router.get("/setup-status", response_model=SetupStatusResponse)
async def setup_status(db: DbSession) -> SetupStatusResponse:
    """Public, non-sensitive: tells the UI whether first-run setup is needed."""
    return SetupStatusResponse(setup_completed=await user_service.count_users(db) > 0)


@router.post("/bootstrap", response_model=LoginResponse, status_code=status.HTTP_201_CREATED)
async def bootstrap_owner(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    _rl: BootstrapRateLimit,
) -> LoginResponse:
    """Create the single owner account. Only works while no user exists."""
    if await user_service.count_users(db) > 0:
        raise Conflict("Setup has already been completed")

    user = await user_service.create_owner(
        db,
        email=payload.email,
        password=payload.password,
        display_name=payload.email.split("@")[0],
    )
    prefs = await _user_settings(db, user.id)
    raw_token, session = await session_service.create(
        db,
        user_id=user.id,
        user_agent=request.headers.get("user-agent"),
        ip_hash=hashed_ip(request, settings),
    )
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user.id),
        action="auth.bootstrap",
        outcome="allowed",
        target_type="user",
        target_id=str(user.id),
        level=5,
        meta={"ip": client_ip(request)},
    )
    await db.commit()
    _set_session_cookie(response, settings, raw_token)

    return LoginResponse(
        user=UserOut.model_validate(user),
        csrf_token=session.csrf_secret,
        expires_at=session.expires_at,
        mode=prefs.operating_mode,
        autonomy_paused=prefs.autonomy_paused,
    )


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    _rl: LoginRateLimit,
) -> LoginResponse:
    try:
        user = await user_service.authenticate(
            db, email=payload.email, password=payload.password
        )
    except Unauthenticated as exc:
        await db.rollback()
        await audit.record(
            db,
            actor_type="user",
            actor_id=user_service.normalize_email(payload.email),
            action="auth.login",
            outcome="denied",
            level=0,
            meta={"reason": exc.message, "ip": client_ip(request)},
        )
        await db.commit()
        raise

    user_id = user.id
    if not await _verify_second_factor(user, settings, payload.totp_code):
        await db.rollback()
        await audit.record(
            db,
            actor_type="user",
            actor_id=str(user_id),
            action="auth.login",
            outcome="denied",
            level=0,
            meta={"reason": "invalid_totp", "ip": client_ip(request)},
        )
        await db.commit()
        raise Unauthenticated("Invalid authentication code", code="INVALID_TOTP")

    prefs = await _user_settings(db, user.id)
    raw_token, session = await session_service.create(
        db,
        user_id=user.id,
        user_agent=request.headers.get("user-agent"),
        ip_hash=hashed_ip(request, settings),
    )
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user.id),
        action="auth.login",
        outcome="allowed",
        level=0,
        meta={"ip": client_ip(request)},
    )
    await db.commit()
    _set_session_cookie(response, settings, raw_token)

    return LoginResponse(
        user=UserOut.model_validate(user),
        csrf_token=session.csrf_secret,
        expires_at=session.expires_at,
        mode=prefs.operating_mode,
        autonomy_paused=prefs.autonomy_paused,
    )


@router.get("/session", response_model=SessionResponse)
async def read_session(
    db: DbSession,
    session: CurrentSession,
    user: CurrentUser,
) -> SessionResponse:
    prefs = await _user_settings(db, user.id)
    await db.commit()
    return SessionResponse(
        user=UserOut.model_validate(user),
        csrf_token=session.csrf_secret,
        mode=prefs.operating_mode,
        autonomy_paused=prefs.autonomy_paused,
        session_expires_at=session.expires_at,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    db: DbSession,
    settings: AppSettings,
    session: CurrentSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> Response:
    await session_service.revoke(db, session)
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="auth.logout",
        outcome="allowed",
        target_type="session",
        target_id=str(session.id),
    )
    await db.commit()
    _clear_session_cookie(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    response: Response,
    db: DbSession,
    settings: AppSettings,
    session: CurrentSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> Response:
    count = await session_service.revoke_all(db, user.id)
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="auth.logout_all",
        outcome="allowed",
        target_type="user",
        target_id=str(user.id),
        meta={"revoked_count": count},
    )
    await db.commit()
    _clear_session_cookie(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/sessions", response_model=list[SessionInfo])
async def list_sessions(
    db: DbSession,
    session: CurrentSession,
    user: CurrentUser,
) -> list[SessionInfo]:
    rows = await session_service.list_active(db, user.id)
    await db.commit()
    return [
        SessionInfo(
            id=row.id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            user_agent=row.user_agent,
            current=(row.id == session.id),
        )
        for row in rows
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    session_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> Response:
    target = await db.get(AuthSession, session_id)
    # Object-level check: a session may only be revoked by its owner.
    if target is None or target.user_id != user.id:
        raise ValidationFailed("Session not found", code="NOT_FOUND", status_code=404)
    await session_service.revoke(db, target)
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="auth.session_revoked",
        outcome="allowed",
        target_type="session",
        target_id=str(target.id),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/reauth", response_model=ReauthResponse)
async def reauth(
    payload: ReauthRequest,
    db: DbSession,
    settings: AppSettings,
    session: CurrentSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
    _rl: ReauthRateLimit,
) -> ReauthResponse:
    """Issue a short-lived grant required for L5 actions."""
    if not verify_password(payload.password, user.password_hash):
        await audit.record(
            db,
            actor_type="user",
            actor_id=audit_actor(user),
            action="auth.reauth",
            outcome="denied",
            level=5,
        )
        await db.commit()
        raise Unauthenticated("Password is incorrect")

    if not await _verify_second_factor(user, settings, payload.totp_code):
        raise Unauthenticated("Invalid authentication code", code="INVALID_TOTP")

    raw_token, expires_at = await session_service.issue_reauth(db, session)
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="auth.reauth",
        outcome="allowed",
        level=5,
    )
    await db.commit()
    return ReauthResponse(reauth_token=raw_token, expires_at=expires_at)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    payload: PasswordChangeRequest,
    db: DbSession,
    session: CurrentSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> Response:
    await user_service.change_password(
        db, user, current=payload.current_password, new=payload.new_password
    )
    # Password change invalidates every other session.
    revoked = await session_service.revoke_all(db, user.id, except_id=session.id)
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="auth.password_changed",
        outcome="allowed",
        target_type="user",
        target_id=str(user.id),
        meta={"other_sessions_revoked": revoked},
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# TOTP
# ---------------------------------------------------------------------------


@router.post("/totp/setup", response_model=TotpSetupResponse)
async def totp_setup(
    db: DbSession,
    settings: AppSettings,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> TotpSetupResponse:
    if user.totp_enabled:
        raise Conflict("Two-factor authentication is already enabled")
    secret = generate_totp_secret()
    user.totp_secret_enc = _totp_box(settings).encrypt_text(
        secret, associated_data=str(user.id).encode()
    )
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="auth.totp_setup",
        outcome="allowed",
        target_type="user",
        target_id=str(user.id),
    )
    await db.commit()
    return TotpSetupResponse(
        secret=secret,
        otpauth_url=totp_provisioning_uri(secret, account=user.email),
    )


@router.post("/totp/enable", response_model=TotpStatusResponse)
async def totp_enable(
    payload: TotpCodeRequest,
    db: DbSession,
    settings: AppSettings,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> TotpStatusResponse:
    if user.totp_secret_enc is None:
        raise Conflict("Start TOTP setup first")
    secret = _totp_box(settings).decrypt_text(
        user.totp_secret_enc, associated_data=str(user.id).encode()
    )
    if not verify_totp(secret, payload.code):
        raise ValidationFailed("Invalid authentication code", code="INVALID_TOTP")
    user.totp_enabled = True
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="auth.totp_enabled",
        outcome="allowed",
        target_type="user",
        target_id=str(user.id),
        level=5,
    )
    await db.commit()
    return TotpStatusResponse(enabled=True)


@router.post("/totp/disable", response_model=TotpStatusResponse)
async def totp_disable(
    payload: ReauthRequest,
    db: DbSession,
    settings: AppSettings,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> TotpStatusResponse:
    if not verify_password(payload.password, user.password_hash):
        raise Unauthenticated("Password is incorrect")
    if user.totp_enabled and not await _verify_second_factor(user, settings, payload.totp_code):
        raise ValidationFailed("Invalid authentication code", code="INVALID_TOTP")
    user.totp_enabled = False
    user.totp_secret_enc = None
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="auth.totp_disabled",
        outcome="allowed",
        target_type="user",
        target_id=str(user.id),
        level=5,
    )
    await db.commit()
    return TotpStatusResponse(enabled=False)
