# mypy: ignore-errors
"""Notification service: create, list, mark read, dismiss."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.modules.notifications.models import Notification


async def create_notification(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    kind: str,
    title: str,
    body: str = "",
    domain: str = "system",
    source_ref: str | None = None,
    priority: str = "normal",
    meta: dict[str, Any] | None = None,
    expires_at: datetime | None = None,
    dedupe_source_ref: bool = True,
) -> Notification:
    """Add an in-app notification. Optionally de-duplicates on source_ref+kind."""
    if dedupe_source_ref and source_ref:
        existing = await db.scalar(
            select(Notification).where(
                Notification.user_id == user_id,
                Notification.kind == kind,
                Notification.source_ref == source_ref,
                Notification.status == "unread",
            )
        )
        if existing is not None:
            return existing
    row = Notification(
        user_id=user_id,
        kind=kind,
        title=title,
        body=body,
        domain=domain,
        source_ref=source_ref,
        priority=priority,
        status="unread",
        meta=meta or {},
        expires_at=expires_at,
    )
    db.add(row)
    await db.flush()
    return row


async def list_notifications(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    status: str | None = None,
    domain: str | None = None,
    kind: str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    if status:
        stmt = stmt.where(Notification.status == status)
    else:
        stmt = stmt.where(Notification.status != "deleted")
    if domain:
        stmt = stmt.where(Notification.domain == domain)
    if kind:
        stmt = stmt.where(Notification.kind == kind)
    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(or_(Notification.title.ilike(needle), Notification.body.ilike(needle)))
    stmt = (
        stmt.order_by(Notification.created_at.desc())
        .limit(max(1, min(limit, 100)))
        .offset(max(0, offset))
    )
    return list((await db.scalars(stmt)).all())


async def unread_count(db: AsyncSession, *, user_id: uuid.UUID) -> int:
    value = await db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.status == "unread")
    )
    return int(value or 0)


async def get_owned(db: AsyncSession, *, user_id: uuid.UUID, notification_id: uuid.UUID):
    row = await db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user_id
        )
    )
    if row is None:
        from app.core.errors import NotFound

        raise NotFound("Notification not found")
    return row


async def mark_read(db: AsyncSession, *, user_id: uuid.UUID, notification_id: uuid.UUID):
    row = await get_owned(db, user_id=user_id, notification_id=notification_id)
    if row.status == "unread":
        row.status = "read"
        row.read_at = utcnow()
        await db.flush()
    return row


async def mark_all_read(db: AsyncSession, *, user_id: uuid.UUID) -> int:
    rows = list(
        (
            await db.scalars(
                select(Notification).where(
                    Notification.user_id == user_id, Notification.status == "unread"
                )
            )
        ).all()
    )
    now = utcnow()
    for row in rows:
        row.status = "read"
        row.read_at = now
    await db.flush()
    return len(rows)


async def dismiss(db: AsyncSession, *, user_id: uuid.UUID, notification_id: uuid.UUID) -> None:
    row = await get_owned(db, user_id=user_id, notification_id=notification_id)
    await db.delete(row)
    await db.flush()
