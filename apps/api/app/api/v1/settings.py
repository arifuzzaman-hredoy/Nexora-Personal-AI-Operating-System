"""User settings endpoints (typed, validated, audited)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CsrfProtected,
    CurrentSession,
    CurrentUser,
    DbSession,
    audit_actor,
)
from app.api.schemas import SettingsOut, SettingsPatch
from app.core.errors import Unauthenticated
from app.modules.audit import service as audit
from app.modules.sessions import service as session_service
from app.modules.settings.models import UserSettings
from app.modules.users.models import User

router = APIRouter(prefix="/settings", tags=["settings"])

# Changing the operating mode widens what the system may do; audit it higher.
_ELEVATED = {"operating_mode"}


async def _get_or_create(db: AsyncSession, user: User) -> UserSettings:
    prefs = await db.get(UserSettings, user.id)
    if prefs is None:
        prefs = UserSettings(user_id=user.id)
        db.add(prefs)
        await db.flush()
    return prefs


@router.get("", response_model=SettingsOut)
async def read_settings(db: DbSession, user: CurrentUser) -> SettingsOut:
    prefs = await _get_or_create(db, user)
    await db.commit()
    return SettingsOut.model_validate(prefs)


@router.patch("", response_model=SettingsOut)
async def patch_settings(
    payload: SettingsPatch,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> SettingsOut:
    prefs = await _get_or_create(db, user)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    original_mode = prefs.operating_mode

    for field, value in changes.items():
        setattr(prefs, field, value)

    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="settings.updated",
        outcome="allowed",
        target_type="user_settings",
        target_id=str(user.id),
        level=2 if _ELEVATED & set(changes) else 0,
        meta={
            "changed_fields": sorted(changes),
            "operating_mode": {"from": original_mode, "to": prefs.operating_mode},
        },
    )
    await db.commit()
    return SettingsOut.model_validate(prefs)


@router.post("/autonomy/pause", response_model=SettingsOut)
async def pause_autonomy(
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> SettingsOut:
    """Emergency stop. Deliberately requires no re-auth: stopping must be easy."""
    prefs = await _get_or_create(db, user)
    prefs.autonomy_paused = True
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="autonomy.paused",
        outcome="allowed",
        target_type="user_settings",
        target_id=str(user.id),
        level=5,
        meta={"reason": "manual emergency stop"},
    )
    await db.commit()
    return SettingsOut.model_validate(prefs)


@router.post("/autonomy/resume", response_model=SettingsOut)
async def resume_autonomy(
    db: DbSession,
    session: CurrentSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
    reauth_token: Annotated[str | None, Header(alias="X-Reauth-Token")] = None,
) -> SettingsOut:
    """Resuming autonomy requires a fresh re-authentication grant."""
    if not session_service.reauth_valid(session, reauth_token):
        raise Unauthenticated(
            "Re-authentication required to resume autonomy", code="REAUTH_REQUIRED"
        )

    prefs = await _get_or_create(db, user)
    prefs.autonomy_paused = False
    # A re-auth grant is single-use.
    session.reauth_token_hash = None
    session.reauth_expires_at = None
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="autonomy.resumed",
        outcome="allowed",
        target_type="user_settings",
        target_id=str(user.id),
        level=5,
    )
    await db.commit()
    return SettingsOut.model_validate(prefs)
