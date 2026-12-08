"""Typed user settings — one row per user (schema: core)."""

from __future__ import annotations

import uuid
from datetime import datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    func,
)
from sqlalchemy import (
    Time as SATime,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.modules.users.models import User


class UserSettings(Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint(
            "operating_mode IN ('manual', 'assisted', 'autonomous')", name="mode_valid"
        ),
        CheckConstraint("theme IN ('system', 'light', 'dark')", name="theme_valid"),
        CheckConstraint("week_start BETWEEN 0 AND 6", name="week_start_range"),
        {"schema": "core"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    locale: Mapped[str] = mapped_column(String(16), nullable=False, default="en-US")
    theme: Mapped[str] = mapped_column(String(16), nullable=False, default="system")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    units: Mapped[str] = mapped_column(String(8), nullable=False, default="metric")
    week_start: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    daily_brief_time: Mapped[time | None] = mapped_column(SATime, nullable=True, default=None)

    operating_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    autonomy_paused: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )

    user: Mapped[User] = relationship(back_populates="settings")
