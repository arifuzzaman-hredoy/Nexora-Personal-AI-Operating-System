"""Phase 6: free-first model registry, agent routing, devices, deliveries, Telegram.

Revision ID: 0006_phase6_platform
Revises: 0005_life_computer_workflows
Create Date: 2026-12-09

Additive only: new nullable/defaulted columns on ``ai.providers``/``ai.models``
plus new tables. Existing rows default to ``billing='unknown'`` (paid-locked
under free-only mode) so nothing is silently reclassified as free. Seeds the
Phase 6 provider shells (disabled, keyless) and marks the fake model
``free_local`` (dev-only fake, never a live claim). Neon-ready: no-op for the
schema itself; host/SSL live in DATABASE_URL.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_phase6_platform"
down_revision: str | None = "0005_life_computer_workflows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ---- ai.providers: free-first classification ---------------------------
    op.add_column(
        "providers",
        sa.Column("billing_class", sa.String(length=16), server_default="unknown", nullable=False),
        schema="ai",
    )
    op.add_column(
        "providers",
        sa.Column("hosting", sa.String(length=16), server_default="hosted", nullable=False),
        schema="ai",
    )
    op.add_column("providers", sa.Column("data_policy_note", sa.String(length=400), nullable=True), schema="ai")
    op.add_column("providers", sa.Column("free_tier_note", sa.String(length=400), nullable=True), schema="ai")
    op.create_check_constraint(
        "provider_billing_valid",
        "providers",
        "billing_class IN ('free_local', 'free_tier', 'paid', 'unknown')",
        schema="ai",
    )
    op.create_check_constraint(
        "provider_hosting_valid", "providers", "hosting IN ('hosted', 'local')", schema="ai"
    )

    # ---- ai.models: billing/hosting/capabilities/verification -------------
    op.add_column(
        "models",
        sa.Column("billing", sa.String(length=16), server_default="unknown", nullable=False),
        schema="ai",
    )
    op.add_column(
        "models",
        sa.Column("hosting", sa.String(length=16), server_default="hosted", nullable=False),
        schema="ai",
    )
    op.add_column(
        "models",
        sa.Column("supports_coding", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        schema="ai",
    )
    op.add_column(
        "models",
        sa.Column("supports_reasoning", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        schema="ai",
    )
    op.add_column(
        "models",
        sa.Column("supports_audio", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        schema="ai",
    )
    op.add_column(
        "models",
        sa.Column("supports_embedding", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        schema="ai",
    )
    op.add_column(
        "models",
        sa.Column(
            "rate_limits",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        schema="ai",
    )
    op.add_column("models", sa.Column("quota_note", sa.String(length=400), nullable=True), schema="ai")
    op.add_column(
        "models", sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True), schema="ai"
    )
    op.add_column("models", sa.Column("avg_latency_ms", sa.Integer(), nullable=True), schema="ai")
    op.create_check_constraint(
        "model_billing_valid",
        "models",
        "billing IN ('free_local', 'free_tier', 'paid', 'unknown')",
        schema="ai",
    )
    op.create_check_constraint(
        "model_hosting_valid", "models", "hosting IN ('hosted', 'local')", schema="ai"
    )

    # ---- ai.agent_model_assignments ---------------------------------------
    op.create_table(
        "agent_model_assignments",
        sa.Column("role", sa.String(length=40), nullable=False),
        sa.Column("provider_name", sa.String(length=40), nullable=True),
        sa.Column("model_id", sa.String(length=120), nullable=True),
        sa.Column(
            "fallback_chain",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["updated_by"], ["core.users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("role", name="uq_agent_assignment_role"),
        schema="ai",
    )

    # ---- ai.model_benchmarks ----------------------------------------------
    op.create_table(
        "model_benchmarks",
        sa.Column("provider_name", sa.String(length=40), nullable=False),
        sa.Column("model_id", sa.String(length=120), nullable=False),
        sa.Column("suite", sa.String(length=80), server_default="nexora-core-v1", nullable=False),
        sa.Column("score", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("passed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["created_by"], ["core.users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        schema="ai",
    )
    op.create_index(
        "ix_model_benchmarks_model",
        "model_benchmarks",
        ["provider_name", "model_id", "created_at"],
        schema="ai",
    )

    # ---- core.devices -------------------------------------------------------
    op.create_table(
        "devices",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=160), server_default="Device", nullable=False),
        sa.Column("kind", sa.String(length=24), server_default="web", nullable=False),
        sa.Column("platform", sa.String(length=120), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_ip", sa.String(length=80), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["core.users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        schema="core",
    )
    op.create_index(
        "ix_devices_user_active",
        "devices",
        ["user_id", "revoked_at", "last_seen_at"],
        schema="core",
    )

    # ---- notifications.preferences + deliveries ----------------------------
    op.create_table(
        "preferences",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "channels",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("quiet_start", sa.String(length=8), nullable=True),
        sa.Column("quiet_end", sa.String(length=8), nullable=True),
        sa.Column("dedup_window_minutes", sa.Integer(), server_default="60", nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["core.users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
        schema="notifications",
    )
    op.create_table(
        "deliveries",
        sa.Column("notification_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("channel", sa.String(length=24), server_default="in_app", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="queued", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_ref", sa.String(length=200), nullable=True),
        sa.Column("error", sa.String(length=400), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["notification_id"], ["notifications.notifications.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["core.users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        schema="notifications",
    )
    op.create_index(
        "ix_notif_deliveries_retry", "deliveries", ["status", "next_retry_at"], schema="notifications"
    )
    op.create_index(
        "ix_notif_deliveries_user", "deliveries", ["user_id", "created_at"], schema="notifications"
    )

    # ---- integrations.telegram_links + telegram_link_codes -----------------
    op.create_table(
        "telegram_links",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(length=120), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["core.users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("telegram_user_id", name="uq_telegram_link_user"),
        schema="integrations",
    )
    op.create_index(
        "ix_telegram_link_owner", "telegram_links", ["user_id", "revoked_at"], schema="integrations"
    )
    op.create_table(
        "telegram_link_codes",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["core.users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        schema="integrations",
    )

    # ---- seed Phase 6 provider shells (disabled, keyless; honest defaults) -
    # billing stays 'unknown' except local Ollama shells ('free_local' refers to
    # the *hosting* cost model; models still need registration + verification).
    op.execute(
        """
        INSERT INTO ai.providers
            (name, base_url, is_enabled, health_status, billing_class, hosting,
             data_policy_note, free_tier_note, created_at, updated_at)
        VALUES
            ('groq', 'https://api.groq.com/openai/v1', false, 'unknown', 'unknown', 'hosted',
             'Hosted inference; prompts leave this machine. Verify data policy before sensitive use.',
             'Free dev tier reported by vendor docs; limits unverified until a key test.',
             now(), now()),
            ('cerebras', 'https://api.cerebras.ai/v1', false, 'unknown', 'unknown', 'hosted',
             'Hosted inference; prompts leave this machine.',
             'Free dev tier reported by vendor docs; unverified until a key test.', now(), now()),
            ('openrouter', 'https://openrouter.ai/api/v1', false, 'unknown', 'unknown', 'hosted',
             'Hosted routing across upstream providers; check per-model retention.',
             'Models with a free suffix are listed free by OpenRouter; still requires verification.', now(), now()),
            ('huggingface', 'https://router.huggingface.co/v1', false, 'unknown', 'unknown', 'hosted',
             'Hosted router; prompts leave this machine.',
             'Free credits vary by account; unverified.', now(), now()),
            ('github_models', 'https://models.github.ai/inference', false, 'unknown', 'unknown', 'hosted',
             'Hosted via GitHub; prompts leave this machine.',
             'Free tier with rate limits reported by GitHub; unverified.', now(), now()),
            ('google_ai_studio', 'https://generativelanguage.googleapis.com/v1beta/openai', false, 'unknown', 'unknown', 'hosted',
             'Google hosted inference; prompts leave this machine.',
             'Gemini API free tier reported by Google; unverified.', now(), now()),
            ('ollama', 'http://127.0.0.1:11434/v1', false, 'unknown', 'free_local', 'local',
             'Local only; prompts stay on this machine.',
             'Local inference is free; limited by CPU/RAM (no CUDA).', now(), now())
        ON CONFLICT (name) DO NOTHING
        """
    )
    # Existing paid-vendor shells + fake classification (no silent free claims).
    op.execute(
        """
        UPDATE ai.providers SET billing_class='paid', hosting='hosted'
        WHERE name IN ('openai', 'anthropic');
        UPDATE ai.providers SET billing_class='unknown', hosting='hosted'
        WHERE name='openai_compatible';
        UPDATE ai.providers SET billing_class='free_local', hosting='local'
        WHERE name='fake';
        UPDATE ai.models SET billing='paid', hosting='hosted'
        WHERE provider_name IN ('openai', 'anthropic');
        UPDATE ai.models SET billing='free_local', hosting='local'
        WHERE provider_name='fake';
        """
    )


def downgrade() -> None:
    op.drop_table("telegram_link_codes", schema="integrations")
    op.drop_index("ix_telegram_link_owner", table_name="telegram_links", schema="integrations")
    op.drop_table("telegram_links", schema="integrations")
    op.drop_index("ix_notif_deliveries_user", table_name="deliveries", schema="notifications")
    op.drop_index("ix_notif_deliveries_retry", table_name="deliveries", schema="notifications")
    op.drop_table("deliveries", schema="notifications")
    op.drop_table("preferences", schema="notifications")
    op.drop_index("ix_devices_user_active", table_name="devices", schema="core")
    op.drop_table("devices", schema="core")
    op.drop_index("ix_model_benchmarks_model", table_name="model_benchmarks", schema="ai")
    op.drop_table("model_benchmarks", schema="ai")
    op.drop_table("agent_model_assignments", schema="ai")
    op.drop_constraint("model_hosting_valid", "models", schema="ai")
    op.drop_constraint("model_billing_valid", "models", schema="ai")
    op.drop_column("models", "avg_latency_ms", schema="ai")
    op.drop_column("models", "last_verified_at", schema="ai")
    op.drop_column("models", "quota_note", schema="ai")
    op.drop_column("models", "rate_limits", schema="ai")
    op.drop_column("models", "supports_embedding", schema="ai")
    op.drop_column("models", "supports_audio", schema="ai")
    op.drop_column("models", "supports_reasoning", schema="ai")
    op.drop_column("models", "supports_coding", schema="ai")
    op.drop_column("models", "hosting", schema="ai")
    op.drop_column("models", "billing", schema="ai")
    op.drop_constraint("provider_hosting_valid", "providers", schema="ai")
    op.drop_constraint("provider_billing_valid", "providers", schema="ai")
    op.drop_column("providers", "free_tier_note", schema="ai")
    op.drop_column("providers", "data_policy_note", schema="ai")
    op.drop_column("providers", "hosting", schema="ai")
    op.drop_column("providers", "billing_class", schema="ai")
