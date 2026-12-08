"""Widen ai.agent_steps.status to hold the awaiting_approval state

Revision ID: 0003_ai_step_status
Revises: 0002_ai_core
Create Date: 2026-12-08

The orchestrator records a tool step in the ``awaiting_approval`` state when a
mutating action becomes a proposal. That value is longer than the original
``varchar(16)`` column, so widen it to ``varchar(24)`` to match ``agent_runs``.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_ai_step_status"
down_revision: str | None = "0002_ai_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "agent_steps",
        "status",
        existing_type=sa.String(length=16),
        type_=sa.String(length=24),
        existing_nullable=False,
        schema="ai",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE ai.agent_steps SET status = 'pending' WHERE status = 'awaiting_approval'"
    )
    op.alter_column(
        "agent_steps",
        "status",
        existing_type=sa.String(length=24),
        type_=sa.String(length=16),
        existing_nullable=False,
        schema="ai",
    )
