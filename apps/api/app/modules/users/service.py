"""User account service: owner bootstrap, authentication, password changes."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import Conflict, Unauthenticated, ValidationFailed
from app.core.logging import get_logger
from app.core.security import (
    WeakPasswordError,
    burn_password_check,
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.db.base import utcnow
from app.modules.settings.models import UserSettings
from app.modules.users.models import User

logger = get_logger("nexora.users")


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def count_users(db: AsyncSession) -> int:
    return int(await db.scalar(select(func.count()).select_from(User)) or 0)


async def get_by_id(db: AsyncSession, user_id: object) -> User | None:
    return await db.scalar(select(User).where(User.id == user_id))


async def get_by_email(db: AsyncSession, email: str) -> User | None:
    return await db.scalar(select(User).where(User.email == normalize_email(email)))


async def create_owner(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    display_name: str,
    timezone: str = "UTC",
    allow_existing: bool = False,
) -> User:
    """Create the single owner account. Refuses to create a second owner."""
    if not allow_existing and await count_users(db) > 0:
        raise Conflict("An owner account already exists")

    try:
        validate_password_strength(password)
    except WeakPasswordError as exc:
        raise ValidationFailed(str(exc), details={"field": "password"}) from exc

    normalized = normalize_email(email)
    if await get_by_email(db, normalized) is not None:
        raise Conflict("Email is already registered")

    user = User(
        email=normalized,
        password_hash=hash_password(password),
        display_name=display_name.strip() or normalized.split("@")[0],
        role="owner",
        password_changed_at=utcnow(),
    )
    user.settings = UserSettings(timezone=timezone)
    db.add(user)
    await db.flush()
    logger.info("owner_created", user_id=str(user.id))
    return user


async def authenticate(db: AsyncSession, *, email: str, password: str) -> User:
    """Authenticate or raise Unauthenticated.

    Failed-attempt counters are committed before raising so that lockout
    survives the request rollback path.
    """
    settings = get_settings()
    user = await get_by_email(db, email)
    now = utcnow()

    if user is None or not user.is_active:
        burn_password_check(password)
        raise Unauthenticated("Invalid email or password")

    if user.locked_until is not None and user.locked_until > now:
        raise Unauthenticated(
            "Account temporarily locked",
            details={"locked_until": user.locked_until.isoformat()},
        )

    if not verify_password(password, user.password_hash):
        user.failed_attempts += 1
        remaining = max(0, settings.login_max_failures - user.failed_attempts)
        details: dict[str, object] = {"attempts_remaining": remaining}
        if user.failed_attempts >= settings.login_max_failures:
            user.locked_until = now + timedelta(minutes=settings.login_lock_minutes)
            user.failed_attempts = 0
            details = {"locked_until": user.locked_until.isoformat()}
        await db.commit()
        raise Unauthenticated("Invalid email or password", details=details)

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    await db.flush()
    return user


async def change_password(db: AsyncSession, user: User, *, current: str, new: str) -> None:
    if not verify_password(current, user.password_hash):
        raise Unauthenticated("Current password is incorrect")
    try:
        validate_password_strength(new)
    except WeakPasswordError as exc:
        raise ValidationFailed(str(exc), details={"field": "new_password"}) from exc
    if new == current:
        raise ValidationFailed("New password must differ from the current password")
    user.password_hash = hash_password(new)
    user.password_changed_at = utcnow()
    await db.flush()
