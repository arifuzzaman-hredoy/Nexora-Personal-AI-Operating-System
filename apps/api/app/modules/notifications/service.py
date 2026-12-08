# mypy: ignore-errors
"""Notification service: create, list, mark read, dismiss."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.modules.notifications.models import (
    NOTIFICATION_CHANNELS,
    Notification,
    NotificationDelivery,
    NotificationPreference,
)


def _parse_hhmm(value: str | None) -> tuple[int, int] | None:
    if not value:
        return None
    parts = value.split(":")
    if len(parts) != 2:
        return None
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def in_quiet_hours(prefs: NotificationPreference | None, *, now: datetime | None = None) -> bool:
    """Quiet-hours check in UTC (stored window is owner-set HH:MM)."""
    if prefs is None or not prefs.quiet_start or not prefs.quiet_end:
        return False
    start = _parse_hhmm(prefs.quiet_start)
    end = _parse_hhmm(prefs.quiet_end)
    if start is None or end is None:
        return False
    moment = now or utcnow()
    current = (moment.hour, moment.minute)
    if start <= end:
        return start <= current < end
    return current >= start or current < end  # wraps midnight


async def get_preferences(
    db: AsyncSession, *, user_id: uuid.UUID
) -> NotificationPreference:
    row = await db.get(NotificationPreference, user_id)
    if row is None:
        row = NotificationPreference(user_id=user_id, channels={"in_app": True})
        db.add(row)
        await db.flush()
    return row


async def update_preferences(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    channels: dict[str, Any] | None = None,
    quiet_start: str | None = None,
    quiet_end: str | None = None,
    dedup_window_minutes: int | None = None,
    enabled: bool | None = None,
) -> NotificationPreference:
    row = await get_preferences(db, user_id=user_id)
    if channels is not None:
        merged = dict(row.channels or {})
        for key, val in channels.items():
            if key in NOTIFICATION_CHANNELS:
                merged[key] = bool(val)
        row.channels = merged
    if quiet_start is not None:
        row.quiet_start = quiet_start or None
    if quiet_end is not None:
        row.quiet_end = quiet_end or None
    if dedup_window_minutes is not None:
        row.dedup_window_minutes = max(0, min(int(dedup_window_minutes), 10_080))
    if enabled is not None:
        row.enabled = enabled
    await db.flush()
    return row


def _enabled_channels(prefs: NotificationPreference | None) -> list[str]:
    if prefs is None or not prefs.enabled:
        return ["in_app"]
    channels = prefs.channels or {}
    enabled = [name for name in NOTIFICATION_CHANNELS if channels.get(name)]
    if "in_app" not in enabled:
        enabled.insert(0, "in_app")
    return enabled


async def _record_deliveries(
    db: AsyncSession,
    *,
    notification: Notification,
    prefs: NotificationPreference | None,
) -> list[NotificationDelivery]:
    """Create one delivery row per enabled channel with honest initial status."""
    rows: list[NotificationDelivery] = []
    quiet = in_quiet_hours(prefs)
    for channel in _enabled_channels(prefs):
        if channel == "in_app":
            status = "sent"
            error = None
        elif quiet:
            status = "skipped_quiet"
            error = "quiet hours (UTC)"
        elif channel == "telegram":
            status = "queued"
            error = None
        else:  # email: recorded queued; the worker marks it blocked (no SMTP)
            status = "queued"
            error = None
        row = NotificationDelivery(
            notification_id=notification.id,
            user_id=notification.user_id,
            channel=channel,
            status=status,
            attempts=1 if channel == "in_app" else 0,
            error=error,
        )
        db.add(row)
        rows.append(row)
    await db.flush()
    return rows


async def process_deliveries(
    db: AsyncSession,
    *,
    settings: Any,
    user_id: uuid.UUID | None = None,
    limit: int = 20,
) -> dict[str, int]:
    """Attempt queued external deliveries once (bounded; retry with backoff).

    Telegram sends only when a bot token + linked chat exist (opt-in via
    preferences). Email has no transport configured → honest ``blocked``.
    Nothing is sent to unlinked/unauthorized identities, ever.
    """
    from sqlalchemy import or_ as _or

    now = utcnow()
    stmt = (
        select(NotificationDelivery)
        .where(
            NotificationDelivery.status == "queued",
            _or(
                NotificationDelivery.next_retry_at.is_(None),
                NotificationDelivery.next_retry_at <= now,
            ),
        )
        .order_by(NotificationDelivery.created_at.asc())
        .limit(max(1, min(limit, 100)))
    )
    if user_id is not None:
        stmt = stmt.where(NotificationDelivery.user_id == user_id)
    rows = list((await db.scalars(stmt)).all())
    summary = {"attempted": 0, "sent": 0, "blocked": 0, "failed": 0}
    prefs_cache: dict[uuid.UUID, NotificationPreference] = {}
    for row in rows:
        summary["attempted"] += 1
        row.attempts += 1
        note = await db.get(Notification, row.notification_id)
        if note is None:
            row.status = "failed"
            row.error = "notification missing"
            summary["failed"] += 1
            continue
        prefs = prefs_cache.get(row.user_id)
        if prefs is None:
            prefs = prefs_cache[row.user_id] = await get_preferences(db, user_id=row.user_id)
        if in_quiet_hours(prefs):
            row.status = "skipped_quiet"
            row.error = "quiet hours (UTC)"
            summary["blocked"] += 1
            continue
        if row.channel == "telegram":
            from app.modules.integrations.telegram_service import send_telegram_message

            text = f"{note.title}\n{note.body}".strip()
            ok, detail = await send_telegram_message(
                db, settings=settings, user_id=row.user_id, text=text[:4000]
            )
            if ok:
                row.status = "sent"
                row.provider_ref = detail
                row.error = None
                summary["sent"] += 1
            elif detail.startswith("blocked:"):
                row.status = "blocked"
                row.error = detail[:400]
                summary["blocked"] += 1
            else:
                row.error = detail[:400]
                if row.attempts >= 3:
                    row.status = "failed"
                    summary["failed"] += 1
                else:
                    from datetime import timedelta

                    row.next_retry_at = now + timedelta(minutes=2**row.attempts)
                    summary["failed"] += 1
        elif row.channel == "email":
            row.status = "blocked"
            row.error = "blocked: email transport not configured (no SMTP settings)"
            summary["blocked"] += 1
        else:
            row.status = "sent"
            summary["sent"] += 1
    await db.flush()
    return summary


async def list_deliveries(
    db: AsyncSession, *, user_id: uuid.UUID, limit: int = 50
) -> list[NotificationDelivery]:
    rows = (
        await db.scalars(
            select(NotificationDelivery)
            .where(NotificationDelivery.user_id == user_id)
            .order_by(NotificationDelivery.created_at.desc())
            .limit(max(1, min(limit, 100)))
        )
    ).all()
    return list(rows)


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
    """Add an in-app notification (+ delivery rows per preferences).

    De-duplicates on (kind, source_ref) while an unread copy exists, and
    within the owner's dedup window for identical source refs.
    """
    prefs = await get_preferences(db, user_id=user_id)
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
        if prefs.dedup_window_minutes > 0:
            from datetime import timedelta

            cutoff = utcnow() - timedelta(minutes=prefs.dedup_window_minutes)
            recent = await db.scalar(
                select(Notification).where(
                    Notification.user_id == user_id,
                    Notification.kind == kind,
                    Notification.source_ref == source_ref,
                    Notification.created_at >= cutoff,
                )
            )
            if recent is not None:
                return recent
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
    await _record_deliveries(db, notification=row, prefs=prefs)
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
