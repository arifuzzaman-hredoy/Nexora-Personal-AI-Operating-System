"""Mission 18/22 hardening: unique idempotency key for agent tasks.

Revision ID: 0009_agent_task_idempotency
Revises: 0008_computer_agent
Create Date: 2026-12-10

Concurrent owner retries with the same ``idempotency_key`` previously raced:
the SELECT-then-INSERT check had no database constraint, so two requests could
both enqueue a task. This adds a unique constraint (Postgres treats NULLs as
distinct, so keyless tasks are unaffected).

Before creating the constraint, duplicate keys already present are cleared on
all but the earliest row. This is a metadata-only correction: tasks are never
deleted and their execution history is unchanged.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0009_agent_task_idempotency"
down_revision: str | None = "0008_computer_agent"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY user_id, idempotency_key
                       ORDER BY created_at, id
                   ) AS rn
            FROM computer.agent_tasks
            WHERE idempotency_key IS NOT NULL
        )
        UPDATE computer.agent_tasks AS t
        SET idempotency_key = NULL
        FROM ranked AS r
        WHERE t.id = r.id AND r.rn > 1
        """
    )
    op.create_unique_constraint(
        "uq_agent_tasks_user_idempotency",
        "agent_tasks",
        ["user_id", "idempotency_key"],
        schema="computer",
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_agent_tasks_user_idempotency",
        "agent_tasks",
        type_="unique",
        schema="computer",
    )
