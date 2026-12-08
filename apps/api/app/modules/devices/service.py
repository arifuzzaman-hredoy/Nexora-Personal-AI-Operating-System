# mypy: ignore-errors
"""Device registry service: register, heartbeat, list, revoke (owner-scoped)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound, ValidationFailed
from app.db.base import utcnow
from app.modules.devices.models import DEVICE_KINDS, Device


async def register_device(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    name: str,
    kind: str = "web",
    platform: str | None = None,
    ip: str | None = None,
    meta: dict[str, Any] | None = None,
) -> Device:
    if kind not in DEVICE_KINDS:
        raise ValidationFailed(f"kind must be one of {DEVICE_KINDS}")
    row = Device(
        user_id=user_id,
        name=name.strip()[:160] or "Device",
        kind=kind,
        platform=(platform or "")[:120] or None,
        last_seen_at=utcnow(),
        last_ip=(ip or "")[:80] or None,
        meta=meta or {},
    )
    db.add(row)
    await db.flush()
    return row


async def list_devices(db: AsyncSession, *, user_id: uuid.UUID) -> list[Device]:
    rows = (
        await db.scalars(
            select(Device)
            .where(Device.user_id == user_id)
            .order_by(Device.revoked_at.isnot(None), Device.last_seen_at.desc())
        )
    ).all()
    return list(rows)


async def get_owned_device(
    db: AsyncSession, *, user_id: uuid.UUID, device_id: uuid.UUID
) -> Device:
    row = await db.scalar(
        select(Device).where(Device.id == device_id, Device.user_id == user_id)
    )
    if row is None:
        raise NotFound("Device not found")
    return row


async def heartbeat(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    device_id: uuid.UUID,
    ip: str | None = None,
) -> Device:
    row = await get_owned_device(db, user_id=user_id, device_id=device_id)
    if row.revoked_at is not None:
        from app.core.errors import PermissionDenied

        raise PermissionDenied("Device has been revoked")
    row.last_seen_at = utcnow()
    if ip:
        row.last_ip = ip[:80]
    await db.flush()
    return row


async def revoke_device(
    db: AsyncSession, *, user_id: uuid.UUID, device_id: uuid.UUID
) -> Device:
    row = await get_owned_device(db, user_id=user_id, device_id=device_id)
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        await db.flush()
    return row
