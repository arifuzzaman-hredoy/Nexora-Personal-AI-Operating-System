# mypy: ignore-errors
"""Notification center API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import AppSettings, CsrfProtected, CurrentUser, DbSession
from app.modules.notifications import service

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    kind: str
    title: str
    body: str
    domain: str
    source_ref: str | None
    priority: str
    status: str
    read_at: datetime | None
    created_at: datetime
    updated_at: datetime
    metadata: dict[str, Any] = {}

    @classmethod
    def from_row(cls, row) -> NotificationOut:
        return cls(
            id=row.id,
            user_id=row.user_id,
            kind=row.kind,
            title=row.title,
            body=row.body,
            domain=row.domain,
            source_ref=row.source_ref,
            priority=row.priority,
            status=row.status,
            read_at=row.read_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
            metadata=row.meta or {},
        )


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(None, max_length=16),
    domain: str | None = Query(None, max_length=60),
    kind: str | None = Query(None, max_length=40),
    q: str | None = Query(None, max_length=200),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[NotificationOut]:
    rows = await service.list_notifications(
        db,
        user_id=user.id,
        status=status,
        domain=domain,
        kind=kind,
        q=q,
        limit=limit,
        offset=offset,
    )
    return [NotificationOut.from_row(row) for row in rows]


@router.get("/unread-count", response_model=dict[str, int])
async def unread_count(db: DbSession, user: CurrentUser) -> dict[str, int]:
    return {"unread": await service.unread_count(db, user_id=user.id)}


class NotificationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field("reminder", max_length=40)
    title: str = Field(..., min_length=1, max_length=300)
    body: str = Field("", max_length=2000)
    domain: str = Field("personal", max_length=60)
    source_ref: str | None = Field(None, max_length=300)
    priority: str = Field("normal", pattern="^(low|normal|high|urgent)$")


@router.post("", response_model=NotificationOut, status_code=201)
async def create(
    payload: NotificationCreate, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> NotificationOut:
    row = await service.create_notification(
        db,
        user_id=user.id,
        kind=payload.kind,
        title=payload.title,
        body=payload.body,
        domain=payload.domain,
        source_ref=payload.source_ref,
        priority=payload.priority,
    )
    await db.commit()
    return NotificationOut.from_row(row)


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def mark_read(
    notification_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> NotificationOut:
    row = await service.mark_read(db, user_id=user.id, notification_id=notification_id)
    await db.commit()
    return NotificationOut.from_row(row)


@router.post("/read-all", response_model=dict[str, int])
async def mark_all_read(db: DbSession, user: CurrentUser, _csrf: CsrfProtected) -> dict[str, int]:
    count = await service.mark_all_read(db, user_id=user.id)
    await db.commit()
    return {"marked_read": count}


@router.post("/{notification_id}/dismiss", status_code=204)
async def dismiss(
    notification_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> None:
    await service.dismiss(db, user_id=user.id, notification_id=notification_id)
    await db.commit()


class PreferencesOut(BaseModel):
    channels: dict[str, Any] = {}
    quiet_start: str | None = None
    quiet_end: str | None = None
    dedup_window_minutes: int = 60
    enabled: bool = True


class PreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channels: dict[str, bool] | None = None
    quiet_start: str | None = Field(default=None, max_length=5)
    quiet_end: str | None = Field(default=None, max_length=5)
    dedup_window_minutes: int | None = Field(default=None, ge=0, le=10080)
    enabled: bool | None = None


@router.get("/preferences", response_model=PreferencesOut)
async def read_preferences(db: DbSession, user: CurrentUser) -> PreferencesOut:
    prefs = await service.get_preferences(db, user_id=user.id)
    await db.commit()
    return PreferencesOut(
        channels=prefs.channels or {},
        quiet_start=prefs.quiet_start,
        quiet_end=prefs.quiet_end,
        dedup_window_minutes=prefs.dedup_window_minutes,
        enabled=prefs.enabled,
    )


@router.put("/preferences", response_model=PreferencesOut)
async def update_preferences(
    payload: PreferencesUpdate, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> PreferencesOut:
    prefs = await service.update_preferences(
        db,
        user_id=user.id,
        channels=payload.channels,
        quiet_start=payload.quiet_start,
        quiet_end=payload.quiet_end,
        dedup_window_minutes=payload.dedup_window_minutes,
        enabled=payload.enabled,
    )
    await db.commit()
    return PreferencesOut(
        channels=prefs.channels or {},
        quiet_start=prefs.quiet_start,
        quiet_end=prefs.quiet_end,
        dedup_window_minutes=prefs.dedup_window_minutes,
        enabled=prefs.enabled,
    )


class DeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    notification_id: uuid.UUID
    channel: str
    status: str
    attempts: int
    error: str | None
    created_at: datetime


@router.get("/deliveries", response_model=list[DeliveryOut])
async def list_deliveries(
    db: DbSession, user: CurrentUser, limit: int = Query(50, ge=1, le=100)
) -> list[DeliveryOut]:
    rows = await service.list_deliveries(db, user_id=user.id, limit=limit)
    return [DeliveryOut.model_validate(r) for r in rows]


@router.post("/deliveries/run")
async def run_deliveries(
    db: DbSession, user: CurrentUser, settings: AppSettings, _csrf: CsrfProtected
) -> dict[str, int]:
    """Process due queued deliveries for the owner (bounded, single pass)."""
    summary = await service.process_deliveries(db, settings=settings, user_id=user.id)
    await db.commit()
    return summary


@router.get("/timeline", response_model=list[NotificationOut])
async def unified_activity_timeline(
    db: DbSession, user: CurrentUser, limit: int = Query(50, ge=1, le=100)
) -> list[NotificationOut]:
    """Unified activity timeline from notifications + audit events."""
    from sqlalchemy import select

    from app.modules.audit.models import AuditLog

    notifications = await service.list_notifications(db, user_id=user.id, limit=limit)
    result = [NotificationOut.from_row(row) for row in notifications]
    audit_rows = list(
        (
            await db.scalars(
                select(AuditLog)
                .where(AuditLog.actor_id == str(user.id))
                .order_by(AuditLog.occurred_at.desc())
                .limit(limit)
            )
        ).all()
    )
    seen_titles = {n.title for n in result}
    for row in audit_rows:
        title = f"{row.action}"
        if title in seen_titles:
            continue
        result.append(
            NotificationOut(
                id=uuid.UUID(int=row.id),
                user_id=user.id,
                kind="system",
                title=row.action,
                body=f"{row.target_type or ''} {row.target_id or ''}".strip(),
                domain=row.target_type or "system",
                source_ref=row.target_id,
                priority="normal",
                status="read",
                read_at=row.occurred_at,
                created_at=row.occurred_at,
                updated_at=row.occurred_at,
                metadata=row.meta or {},
            )
        )
    result.sort(key=lambda item: item.created_at, reverse=True)
    return result[:limit]
