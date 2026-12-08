# mypy: ignore-errors
"""Devices API (Phase 6): registration, heartbeat, revocation, sync status.

All surfaces share the central backend/memory; a device row is inventory +
presence only. Revoking a device never deletes central data and never
revokes other sessions (auth sessions are managed separately).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.deps import AppSettings, CsrfProtected, CurrentUser, DbSession, audit_actor, client_ip
from app.modules.audit import service as audit
from app.modules.devices import service as device_service

router = APIRouter(prefix="/devices", tags=["devices"])


class DeviceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    kind: str = Field(default="web", pattern="^(web|desktop|mobile|telegram|api)$")
    platform: str | None = Field(default=None, max_length=120)


def _out(row) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "kind": row.kind,
        "platform": row.platform,
        "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
        "revoked": row.revoked_at is not None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("")
async def list_devices(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    rows = await device_service.list_devices(db, user_id=user.id)
    return [_out(r) for r in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
async def register(
    payload: DeviceCreate,
    request: Request,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    row = await device_service.register_device(
        db, user_id=user.id, name=payload.name, kind=payload.kind,
        platform=payload.platform, ip=client_ip(request),
    )
    await audit.record(
        db, actor_type="user", actor_id=audit_actor(user), action="device.registered",
        outcome="allowed", target_type="device", target_id=str(row.id), level=1,
        meta={"kind": row.kind},
    )
    await db.commit()
    return _out(row)


@router.post("/{device_id}/heartbeat")
async def heartbeat(
    device_id: uuid.UUID, request: Request, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await device_service.heartbeat(
        db, user_id=user.id, device_id=device_id, ip=client_ip(request)
    )
    await db.commit()
    return _out(row)


@router.post("/{device_id}/revoke")
async def revoke(
    device_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await device_service.revoke_device(db, user_id=user.id, device_id=device_id)
    await audit.record(
        db, actor_type="user", actor_id=audit_actor(user), action="device.revoked",
        outcome="allowed", target_type="device", target_id=str(row.id), level=2,
        meta={"kind": row.kind},
    )
    await db.commit()
    return _out(row)


@router.get("/sync-status")
async def sync_status(db: DbSession, user: CurrentUser, settings: AppSettings) -> dict[str, Any]:
    """Central-state summary: every surface reads/writes this same backend."""
    from app.modules.ai.models import Conversation
    from app.modules.memory.models import MemoryItem
    from app.modules.notifications.models import Notification

    devices = await device_service.list_devices(db, user_id=user.id)
    active_devices = sum(1 for d in devices if d.revoked_at is None)
    conversations = int(
        await db.scalar(
            select(func.count()).select_from(Conversation).where(Conversation.user_id == user.id)
        )
        or 0
    )
    memories = int(
        await db.scalar(
            select(func.count())
            .select_from(MemoryItem)
            .where(MemoryItem.user_id == user.id, MemoryItem.status == "active")
        )
        or 0
    )
    unread = int(
        await db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.status == "unread")
        )
        or 0
    )
    return {
        "architecture": "central backend (single source of truth)",
        "active_devices": active_devices,
        "revoked_devices": len(devices) - active_devices,
        "conversations": conversations,
        "active_memories": memories,
        "unread_notifications": unread,
        "database_primary": settings.database_primary,
        "neon_configured": settings.is_neon_database,
        "note": (
            "Settings, conversations, memory, tasks and workflows live "
            "centrally; devices hold no divergent copies."
        ),
    }
