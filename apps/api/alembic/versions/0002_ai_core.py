"""AI core schema: providers, models, conversations, runs, tools, approvals

Revision ID: 0002_ai_core
Revises: 0001_initial
Create Date: 2026-12-08

Creates the ``ai`` schema and the Phase 3 execution tables. Seeds provider rows
(no keys) and the deterministic fake model used by tests and by development when
no live provider is configured.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_ai_core"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS ai")

    op.create_table(
        "providers",
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("base_url", sa.String(length=400), nullable=True),
        sa.Column("api_key_enc", sa.LargeBinary(), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("health_status", sa.String(length=16), server_default="unknown", nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.String(length=400), nullable=True),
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
        sa.CheckConstraint(
            "health_status IN ('unknown', 'ok', 'error')", name="ck_providers_provider_health_valid"
        ),
        sa.PrimaryKeyConstraint("name", name="pk_providers"),
        schema="ai",
    )

    op.create_table(
        "models",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider_name", sa.String(length=40), nullable=False),
        sa.Column("model_id", sa.String(length=120), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("context_window", sa.Integer(), nullable=False),
        sa.Column("max_output", sa.Integer(), nullable=False),
        sa.Column("supports_tools", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("supports_vision", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("supports_json", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("input_cost_per_mtok", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("output_cost_per_mtok", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("tier", sa.String(length=16), server_default="standard", nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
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
        sa.CheckConstraint("context_window > 0", name="ck_models_context_positive"),
        sa.CheckConstraint("max_output > 0", name="ck_models_output_positive"),
        sa.CheckConstraint(
            "tier IN ('fast', 'standard', 'reasoning')", name="ck_models_tier_valid"
        ),
        sa.ForeignKeyConstraint(
            ["provider_name"],
            ["ai.providers.name"],
            name="fk_models_provider_name_providers",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_models"),
        sa.UniqueConstraint("provider_name", "model_id", name="uq_models_provider_model"),
        schema="ai",
    )
    op.create_index(
        "ix_models_provider_name", "models", ["provider_name"], unique=False, schema="ai"
    )

    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("mode", sa.String(length=16), server_default="manual", nullable=False),
        sa.Column("pinned", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("token_count", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "cost_usd", sa.Numeric(precision=12, scale=6), server_default="0", nullable=False
        ),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "mode IN ('manual', 'assisted', 'autonomous')",
            name="ck_conversations_conversation_mode_valid",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name="fk_conversations_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_conversations"),
        schema="ai",
    )
    op.create_index(
        "ix_conversations_user_id", "conversations", ["user_id"], unique=False, schema="ai"
    )
    op.create_index(
        "ix_conversations_user_recent",
        "conversations",
        ["user_id", "last_message_at"],
        unique=False,
        schema="ai",
    )

    op.create_table(
        "agent_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trigger", sa.String(length=16), server_default="chat", nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="queued", nullable=False),
        sa.Column("intent", sa.String(length=80), nullable=True),
        sa.Column(
            "packs",
            postgresql.ARRAY(sa.String(length=40)),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("plan", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "warnings", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("model_id", sa.String(length=160), nullable=True),
        sa.Column("token_in", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("token_out", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "cost_usd", sa.Numeric(precision=12, scale=6), server_default="0", nullable=False
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'planning', 'executing', 'awaiting_approval', "
            "'completed', 'failed', 'cancelled')",
            name="ck_agent_runs_run_status_valid",
        ),
        sa.CheckConstraint(
            "trigger IN ('chat', 'schedule', 'monitor', 'api')",
            name="ck_agent_runs_run_trigger_valid",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["ai.conversations.id"],
            name="fk_agent_runs_conversation_id_conversations",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name="fk_agent_runs_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_runs"),
        schema="ai",
    )
    op.create_index(
        "ix_agent_runs_conversation",
        "agent_runs",
        ["conversation_id", "created_at"],
        unique=False,
        schema="ai",
    )
    op.create_index(
        "ix_agent_runs_user", "agent_runs", ["user_id", "created_at"], unique=False, schema="ai"
    )

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "citations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column(
            "attachments",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("token_in", sa.Integer(), server_default="0", nullable=False),
        sa.Column("token_out", sa.Integer(), server_default="0", nullable=False),
        sa.Column("model_id", sa.String(length=160), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('user', 'assistant', 'system', 'tool')",
            name="ck_messages_message_role_valid",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["ai.conversations.id"],
            name="fk_messages_conversation_id_conversations",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_messages"),
        schema="ai",
    )
    op.create_index(
        "ix_messages_conversation_created",
        "messages",
        ["conversation_id", "created_at"],
        unique=False,
        schema="ai",
    )

    op.create_table(
        "agent_steps",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("tool", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=True),
        sa.Column("input", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('plan', 'tool', 'llm', 'verify', 'synthesis')",
            name="ck_agent_steps_step_kind_valid",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["ai.agent_runs.id"],
            name="fk_agent_steps_run_id_agent_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_steps"),
        sa.UniqueConstraint("run_id", "seq", name="uq_agent_steps_run_seq"),
        schema="ai",
    )

    op.create_table(
        "llm_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model_id", sa.String(length=120), nullable=False),
        sa.Column("purpose", sa.String(length=16), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completion_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "cost_usd", sa.Numeric(precision=12, scale=6), server_default="0", nullable=False
        ),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "purpose IN ('plan', 'synthesize', 'classify')",
            name="ck_llm_calls_llm_purpose_valid",
        ),
        sa.CheckConstraint("status IN ('ok', 'error')", name="ck_llm_calls_llm_status_valid"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["ai.agent_runs.id"],
            name="fk_llm_calls_run_id_agent_runs",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_llm_calls"),
        schema="ai",
    )
    op.create_index(
        "ix_llm_calls_run", "llm_calls", ["run_id", "created_at"], unique=False, schema="ai"
    )

    op.create_table(
        "usage_daily",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("calls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("prompt_tokens", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("completion_tokens", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "cost_usd", sa.Numeric(precision=12, scale=6), server_default="0", nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name="fk_usage_daily_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "day", name="pk_usage_daily"),
        schema="ai",
    )

    op.create_table(
        "tool_definitions",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("pack", sa.String(length=40), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("mutating", sa.Boolean(), nullable=False),
        sa.Column("requires_approval", sa.Boolean(), nullable=False),
        sa.Column(
            "input_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("is_enabled", sa.Boolean(), server_default="true", nullable=False),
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
        sa.CheckConstraint("level BETWEEN 0 AND 5", name="ck_tool_definitions_tool_level_range"),
        sa.PrimaryKeyConstraint("name", name="pk_tool_definitions"),
        schema="ai",
    )

    op.create_table(
        "action_proposals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tool", sa.String(length=120), nullable=False),
        sa.Column(
            "args", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("args_hash", sa.String(length=64), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("preview_md", sa.Text(), nullable=False),
        sa.Column("risk", sa.String(length=16), server_default="low", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'executed', 'failed', 'expired')",
            name="ck_action_proposals_proposal_status_valid",
        ),
        sa.CheckConstraint(
            "level BETWEEN 0 AND 5", name="ck_action_proposals_proposal_level_range"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["ai.conversations.id"],
            name="fk_action_proposals_conversation_id_conversations",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["ai.agent_runs.id"],
            name="fk_action_proposals_run_id_agent_runs",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name="fk_action_proposals_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_action_proposals"),
        schema="ai",
    )
    op.create_index(
        "ix_action_proposals_user_status",
        "action_proposals",
        ["user_id", "status", "created_at"],
        unique=False,
        schema="ai",
    )

    op.create_table(
        "approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("proposal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("args_hash", sa.String(length=64), nullable=False),
        sa.Column("reauth_used", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("note", sa.String(length=400), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "decision IN ('approved', 'rejected')", name="ck_approvals_decision_valid"
        ),
        sa.ForeignKeyConstraint(
            ["proposal_id"],
            ["ai.action_proposals.id"],
            name="fk_approvals_proposal_id_action_proposals",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name="fk_approvals_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_approvals"),
        sa.UniqueConstraint("proposal_id", name="uq_approvals_one_decision_per_proposal"),
        schema="ai",
    )

    op.create_table(
        "tool_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("proposal_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tool", sa.String(length=120), nullable=False),
        sa.Column("args_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'error', 'denied')",
            name="ck_tool_executions_execution_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["proposal_id"],
            ["ai.action_proposals.id"],
            name="fk_tool_executions_proposal_id_action_proposals",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["ai.agent_runs.id"],
            name="fk_tool_executions_run_id_agent_runs",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name="fk_tool_executions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tool_executions"),
        schema="ai",
    )
    op.create_index(
        "ix_tool_executions_run",
        "tool_executions",
        ["run_id", "created_at"],
        unique=False,
        schema="ai",
    )

    # ---- seed: providers (unconfigured) and the deterministic fake model ----
    op.execute(
        """
        INSERT INTO ai.providers (name, is_enabled, health_status, notes) VALUES
            ('fake', true, 'ok', 'Deterministic provider for tests and offline development'),
            ('openai', false, 'unknown', 'Configure a key in Settings to enable'),
            ('anthropic', false, 'unknown', 'Configure a key in Settings to enable'),
            ('openai_compatible', false, 'unknown', 'Set a base URL and key in Settings')
        """
    )
    op.execute(
        """
        INSERT INTO ai.models (
            id, provider_name, model_id, display_name, context_window, max_output,
            supports_tools, supports_vision, supports_json, input_cost_per_mtok,
            output_cost_per_mtok, tier, is_default, is_enabled, metadata
        ) VALUES (
            '00000000-0000-7000-8000-000000000001', 'fake', 'nexora-fake-1',
            'Fake (deterministic)', 32768, 4096, true, false, true,
            1.0000, 2.0000, 'fast', true, true,
            '{"seeded": true, "pricing": "test-only"}'
        )
        """
    )


def downgrade() -> None:
    op.drop_index("ix_tool_executions_run", table_name="tool_executions", schema="ai")
    op.drop_table("tool_executions", schema="ai")
    op.drop_table("approvals", schema="ai")
    op.drop_index("ix_action_proposals_user_status", table_name="action_proposals", schema="ai")
    op.drop_table("action_proposals", schema="ai")
    op.drop_table("tool_definitions", schema="ai")
    op.drop_table("usage_daily", schema="ai")
    op.drop_index("ix_llm_calls_run", table_name="llm_calls", schema="ai")
    op.drop_table("llm_calls", schema="ai")
    op.drop_table("agent_steps", schema="ai")
    op.drop_index("ix_messages_conversation_created", table_name="messages", schema="ai")
    op.drop_table("messages", schema="ai")
    op.drop_index("ix_agent_runs_user", table_name="agent_runs", schema="ai")
    op.drop_index("ix_agent_runs_conversation", table_name="agent_runs", schema="ai")
    op.drop_table("agent_runs", schema="ai")
    op.drop_index("ix_conversations_user_recent", table_name="conversations", schema="ai")
    op.drop_index("ix_conversations_user_id", table_name="conversations", schema="ai")
    op.drop_table("conversations", schema="ai")
    op.drop_index("ix_models_provider_name", table_name="models", schema="ai")
    op.drop_table("models", schema="ai")
    op.drop_table("providers", schema="ai")
    op.execute("DROP SCHEMA IF EXISTS ai CASCADE")
