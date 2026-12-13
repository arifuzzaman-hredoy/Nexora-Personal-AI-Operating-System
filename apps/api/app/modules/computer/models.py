# mypy: ignore-errors
"""Phase 5 computer-control persistence (schema ``computer``)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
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


class AgentTask(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Durable task queue for the Windows Local Agent (Mission 15).

    Lifecycle: pending_approval -> queued -> executing -> completed | failed,
    with rejected / expired / cancelled terminal branches. Claiming is atomic
    (FOR UPDATE SKIP LOCKED), and the status check on result submission makes
    duplicate or replayed deliveries unable to execute an action twice.
    """

    __tablename__ = "agent_tasks"
    __table_args__ = (
        Index("ix_agent_tasks_device_status", "device_id", "status", "created_at"),
        Index("ix_agent_tasks_user_status", "user_id", "status", "created_at"),
        # Postgres treats NULLs as distinct, so tasks without a key are
        # unaffected; concurrent retries with the same key can never create a
        # second row (the API catches IntegrityError and returns the winner).
        UniqueConstraint("user_id", "idempotency_key", name="uq_agent_tasks_user_idempotency"),
        {"schema": S},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.devices.id", ondelete="SET NULL"), nullable=True
    )
    capability: Mapped[str] = mapped_column(String(80), nullable=False)
    args: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    level: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="queued", server_default="queued"
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    requested_by: Mapped[str] = mapped_column(
        String(40), nullable=False, default="owner", server_default="owner"
    )
