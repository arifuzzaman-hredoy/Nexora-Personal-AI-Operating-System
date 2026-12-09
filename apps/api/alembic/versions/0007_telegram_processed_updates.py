"""Phase 3.5: durable Telegram webhook update idempotency ledger.

Revision ID: 0007_telegram_processed_updates
Revises: 0006_phase6_platform
Create Date: 2026-12-09

Additive only: new table under the ``integrations`` schema recording processed
Telegram ``update_id`` values. The unique constraint on ``update_id`` provides
database-level exactly-once idempotency semantics across restarts and instances.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_telegram_processed_updates"
down_revision: str | None = "0006_phase6_platform"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "telegram_processed_updates",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("update_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("update_id", name="uq_telegram_update_id"),
        schema="integrations",
    )
    op.create_index(
        "ix_telegram_update_processed_at",
        "telegram_processed_updates",
        ["processed_at"],
        unique=False,
        schema="integrations",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_telegram_update_processed_at",
        table_name="telegram_processed_updates",
        schema="integrations",
    )
    op.drop_table("telegram_processed_updates", schema="integrations")
