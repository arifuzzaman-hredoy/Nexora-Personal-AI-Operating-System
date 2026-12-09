"""Mission 15: Windows Local Agent identity columns + durable task queue.

Revision ID: 0008_computer_agent
Revises: 0007_telegram_processed_updates
Create Date: 2026-12-09

Additive only:
* ``core.devices`` gains agent credential hash (SHA-256 of a paired token),
  agent version, pause timestamp and capability metadata.
* ``computer.agent_tasks`` is the durable execution queue with an explicit
  lifecycle (pending_approval -> queued -> executing -> completed/failed and
  terminal rejected/expired/cancelled).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_computer_agent"
down_revision: str | None = "0007_telegram_processed_updates"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("devices", sa.Column("agent_token_hash", sa.String(length=64), nullable=True), schema="core")
    op.add_column("devices", sa.Column("agent_version", sa.String(length=40), nullable=True), schema="core")
    op.add_column(
        "devices", sa.Column("agent_paused_at", sa.DateTime(timezone=True), nullable=True), schema="core"
    )
    op.add_column(
        "devices",
        sa.Column(
            "agent_capabilities",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        schema="core",
    )
    op.create_index(
        "ix_devices_agent_token_hash",
        "devices",
        ["agent_token_hash"],
        unique=True,
        schema="core",
    )

    op.create_table(
        "agent_tasks",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("device_id", sa.UUID(), nullable=True),
        sa.Column("capability", sa.String(length=80), nullable=False),
        sa.Column(
            "args", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("level", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("idempotency_key", sa.String(length=120), nullable=True),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_by", sa.String(length=40), nullable=False, server_default="owner"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["core.users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["core.devices.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        schema="computer",
    )
    op.create_index(
        "ix_agent_tasks_device_status",
        "agent_tasks",
        ["device_id", "status", "created_at"],
        schema="computer",
    )
    op.create_index(
        "ix_agent_tasks_user_status",
        "agent_tasks",
        ["user_id", "status", "created_at"],
        schema="computer",
    )


def downgrade() -> None:
    op.drop_index("ix_agent_tasks_user_status", table_name="agent_tasks", schema="computer")
    op.drop_index("ix_agent_tasks_device_status", table_name="agent_tasks", schema="computer")
    op.drop_table("agent_tasks", schema="computer")
    op.drop_index("ix_devices_agent_token_hash", table_name="devices", schema="core")
    op.drop_column("devices", "agent_capabilities", schema="core")
    op.drop_column("devices", "agent_paused_at", schema="core")
    op.drop_column("devices", "agent_version", schema="core")
    op.drop_column("devices", "agent_token_hash", schema="core")
