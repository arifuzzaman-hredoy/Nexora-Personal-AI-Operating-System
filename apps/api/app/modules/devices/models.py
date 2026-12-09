# mypy: ignore-errors
"""Cross-device registry (schema ``core``).

One central backend + one central memory serve web, desktop, mobile (PWA) and
Telegram. A *device* here is a registered client surface, not a second brain:
it holds no user data of its own beyond an opaque id + metadata, and revoking
it never deletes central data. Auth sessions remain the credential carrier;
devices are inventory + presence for sync status and management UI.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

DEVICE_KINDS = ("web", "desktop", "mobile", "telegram", "api")


class Device(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "devices"
    __table_args__ = (
        Index("ix_devices_user_active", "user_id", "revoked_at", "last_seen_at"),
        Index("ix_devices_agent_token_hash", "agent_token_hash", unique=True),
        {"schema": "core"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(
        String(160), nullable=False, default="Device", server_default="Device"
    )
    kind: Mapped[str] = mapped_column(
        String(24), nullable=False, default="web", server_default="web"
    )
    platform: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ip: Mapped[str | None] = mapped_column(String(80), nullable=True)  # metadata only
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Windows Local Agent identity (Mission 15). Only the SHA-256 of the device
    # token is stored; the plaintext is shown once at pairing. Pausing stops task
    # dispatch without revoking; revoking invalidates the token immediately.
    agent_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agent_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    agent_paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    agent_capabilities: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default="{}"
    )

    def __repr__(self) -> str:
        return f"<Device {self.kind} revoked={self.revoked_at is not None}>"
