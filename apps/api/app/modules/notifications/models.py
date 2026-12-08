# mypy: ignore-errors
"""In-app notification center (schema: notifications).

Notifications are local records for the owner. Nothing here sends external
messages; any external delivery would require explicit per-action approval
through the tool registry + approval system.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

NOTIFICATION_CHANNELS = ("in_app", "telegram", "email")
DELIVERY_STATUSES = ("queued", "sent", "failed", "skipped_quiet", "skipped_dedup", "blocked")

NOTIFICATION_KINDS = (
    "reminder",
    "deadline",
    "overdue",
    "upcoming",
    "schedule_conflict",
    "goal",
    "project",
    "academic",
    "career",
    "finance",
    "health",
    "integration",
    "workflow",
    "approval",
    "proactive",
    "system",
)


class Notification(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_status", "user_id", "status", "created_at"),
        Index("ix_notifications_user_domain", "user_id", "domain"),
        {"schema": "notifications"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False, default="system")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    domain: Mapped[str] = mapped_column(String(60), nullable=False, default="system")
    source_ref: Mapped[str | None] = mapped_column(String(300), nullable=True)
    priority: Mapped[str] = mapped_column(
        String(16), nullable=False, default="normal", server_default="normal"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unread", server_default="unread"
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meta: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default="{}"
    )


class NotificationPreference(Base, TimestampMixin):
    """Per-user delivery preferences: channels, quiet hours, dedup window."""

    __tablename__ = "preferences"
    __table_args__ = ({"schema": "notifications"},)

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    channels: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )  # e.g. {"in_app": true, "telegram": false, "email": false}
    quiet_start: Mapped[str | None] = mapped_column(String(8), nullable=True)  # "HH:MM"
    quiet_end: Mapped[str | None] = mapped_column(String(8), nullable=True)  # "HH:MM"
    dedup_window_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60, server_default="60"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )


class NotificationDelivery(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One delivery attempt-track per (notification, channel).

    ``in_app`` is satisfied by the notification row itself; external channels
    are recorded honestly: ``blocked`` when credentials/opt-in are missing,
    ``skipped_quiet`` inside quiet hours, ``failed`` after send errors.
    """

    __tablename__ = "deliveries"
    __table_args__ = (
        Index("ix_notif_deliveries_retry", "status", "next_retry_at"),
        Index("ix_notif_deliveries_user", "user_id", "created_at"),
        {"schema": "notifications"},
    )

    notification_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("notifications.notifications.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(
        String(24), nullable=False, default="in_app", server_default="in_app"
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="queued", server_default="queued"
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error: Mapped[str | None] = mapped_column(String(400), nullable=True)
