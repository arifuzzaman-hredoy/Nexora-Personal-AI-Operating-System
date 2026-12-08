# mypy: ignore-errors
"""Phase 5 computer-control persistence (schema ``computer``)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

S = "computer"


class ComputerProcessRun(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "process_runs"
    __table_args__ = (
        Index("ix_process_runs_user_created", "user_id", "created_at"),
        Index("ix_process_runs_status", "status"),
        {"schema": S},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="command")
    name: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    command_display: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    cwd_alias: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="running")
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    output_truncated: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default="false"
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default="{}"
    )
