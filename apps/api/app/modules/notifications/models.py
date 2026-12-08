# mypy: ignore-errors
"""In-app notification center (schema: notifications).

Notifications are local records for the owner. Nothing here sends external
messages; any external delivery would require explicit per-action approval
through the tool registry + approval system.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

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
