"""AI schema models: providers, models, conversations, runs, tools, approvals.

Design notes
------------
* ``ai.providers`` stores provider configuration. API keys are AES-256-GCM
  ciphertext (``api_key_enc``); plaintext never reaches the database, logs, or
  an API response.
* ``ai.models`` is the capability and pricing registry. Prices are nullable:
  an unpriced model is usable but cannot contribute to budget accounting.
* Conversations, messages, runs, steps and LLM calls form the execution trace.
* Tool definitions are a catalogue snapshot; the executable code lives in
  ``app.ai.tools``. ``is_enabled`` lets an operator disable a tool without a
  deploy.
* Action proposals are hash-bound: ``args_hash`` is recomputed from the
  canonical arguments at approval and execution time.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow

JSON_DEFAULT = "{}"


BILLING_CLASSES = ("free_local", "free_tier", "paid", "unknown")
HOSTING_CLASSES = ("hosted", "local")
AGENT_ROLES = (
    "orchestrator",
    "research",
    "coding",
    "devops",
    "academic",
    "memory",
    "planning",
    "document",
    "vision",
    "voice",
    "classification",
    "verification",
)


class AIProvider(Base, TimestampMixin):
    __tablename__ = "providers"
    __table_args__ = (
        CheckConstraint(
            "health_status IN ('unknown', 'ok', 'error')", name="provider_health_valid"
        ),
        CheckConstraint(
            "billing_class IN ('free_local', 'free_tier', 'paid', 'unknown')",
            name="provider_billing_valid",
        ),
        CheckConstraint("hosting IN ('hosted', 'local')", name="provider_hosting_valid"),
        {"schema": "ai"},
    )

    # Provider identifiers are stable slugs: openai | anthropic | openai_compatible | fake
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    base_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    api_key_enc: Mapped[bytes | None] = mapped_column(nullable=True)
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    health_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unknown", server_default="unknown"
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(400), nullable=True)
    # Phase 6 free-first classification. ``unknown`` is treated as paid-locked
    # under free-only mode: nothing is assumed free without verification.
    billing_class: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unknown", server_default="unknown"
    )
    hosting: Mapped[str] = mapped_column(
        String(16), nullable=False, default="hosted", server_default="hosted"
    )
    data_policy_note: Mapped[str | None] = mapped_column(String(400), nullable=True)
    free_tier_note: Mapped[str | None] = mapped_column(String(400), nullable=True)

    def __repr__(self) -> str:  # never include key material
        return f"<AIProvider {self.name} enabled={self.is_enabled}>"


class AIModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("provider_name", "model_id", name="uq_models_provider_model"),
        CheckConstraint("tier IN ('fast', 'standard', 'reasoning')", name="tier_valid"),
        CheckConstraint("context_window > 0", name="context_positive"),
        CheckConstraint("max_output > 0", name="output_positive"),
        CheckConstraint(
            "billing IN ('free_local', 'free_tier', 'paid', 'unknown')",
            name="model_billing_valid",
        ),
        CheckConstraint("hosting IN ('hosted', 'local')", name="model_hosting_valid"),
        {"schema": "ai"},
    )

    provider_name: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("ai.providers.name", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    model_id: Mapped[str] = mapped_column(String(120), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, nullable=False)
    max_output: Mapped[int] = mapped_column(Integer, nullable=False)
    supports_tools: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    supports_vision: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    supports_json: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    input_cost_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    output_cost_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    tier: Mapped[str] = mapped_column(
        String(16), nullable=False, default="standard", server_default="standard"
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default="{}"
    )
    # Phase 6 registry: billing/hosting/capabilities/quota verification.
    # ``free_tier`` models are routable under free-only mode only after a
    # recorded verification (``last_verified_at`` set by a live test/benchmark).
    billing: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unknown", server_default="unknown"
    )
    hosting: Mapped[str] = mapped_column(
        String(16), nullable=False, default="hosted", server_default="hosted"
    )
    supports_coding: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    supports_reasoning: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    supports_audio: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    supports_embedding: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    rate_limits: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    quota_note: Mapped[str | None] = mapped_column(String(400), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    avg_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    @property
    def qualified_name(self) -> str:
        return f"{self.provider_name}:{self.model_id}"

    @property
    def is_verified_free(self) -> bool:
        """Routable for free: local-free always; hosted free-tier only if verified."""
        if self.billing == "free_local":
            return True
        return self.billing == "free_tier" and self.last_verified_at is not None


class Conversation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "mode IN ('manual', 'assisted', 'autonomous')", name="conversation_mode_valid"
        ),
        Index("ix_conversations_user_recent", "user_id", "last_message_at"),
        {"schema": "ai"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New conversation")
    mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual", server_default="manual"
    )
    pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    token_count: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0"), server_default="0"
    )
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Message(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant', 'system', 'tool')", name="message_role_valid"
        ),
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
        {"schema": "ai"},
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    citations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    attachments: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    token_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    token_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    model_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class AgentRun(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'planning', 'executing', 'awaiting_approval', "
            "'completed', 'failed', 'cancelled')",
            name="run_status_valid",
        ),
        CheckConstraint(
            "trigger IN ('chat', 'schedule', 'monitor', 'api')", name="run_trigger_valid"
        ),
        Index("ix_agent_runs_conversation", "conversation_id", "created_at"),
        Index("ix_agent_runs_user", "user_id", "created_at"),
        {"schema": "ai"},
    )

    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    trigger: Mapped[str] = mapped_column(
        String(16), nullable=False, default="chat", server_default="chat"
    )
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="queued", server_default="queued"
    )
    intent: Mapped[str | None] = mapped_column(String(80), nullable=True)
    packs: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, default=list, server_default="{}"
    )
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    warnings: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    token_in: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    token_out: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0"), server_default="0"
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class AgentStep(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "agent_steps"
    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_agent_steps_run_seq"),
        CheckConstraint(
            "kind IN ('plan', 'tool', 'llm', 'verify', 'synthesis')", name="step_kind_valid"
        ),
        {"schema": "ai"},
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    tool: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ok")
    level: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    input: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class LLMCall(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "llm_calls"
    __table_args__ = (
        CheckConstraint("purpose IN ('plan', 'synthesize', 'classify')", name="llm_purpose_valid"),
        CheckConstraint("status IN ('ok', 'error')", name="llm_status_valid"),
        Index("ix_llm_calls_run", "run_id", "created_at"),
        {"schema": "ai"},
    )

    run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.agent_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    completion_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0"), server_default="0"
    )
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(8), nullable=False, default="ok")
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class UsageDaily(Base):
    __tablename__ = "usage_daily"
    __table_args__ = ({"schema": "ai"},)

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    prompt_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    completion_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0"), server_default="0"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class ToolDefinition(Base, TimestampMixin):
    __tablename__ = "tool_definitions"
    __table_args__ = (
        CheckConstraint("level BETWEEN 0 AND 5", name="tool_level_range"),
        {"schema": "ai"},
    )

    name: Mapped[str] = mapped_column(String(120), primary_key=True)
    pack: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    mutating: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    input_schema: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=JSON_DEFAULT
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )


class ActionProposal(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "action_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'executed', 'failed', 'expired')",
            name="proposal_status_valid",
        ),
        CheckConstraint("level BETWEEN 0 AND 5", name="proposal_level_range"),
        Index("ix_action_proposals_user_status", "user_id", "status", "created_at"),
        {"schema": "ai"},
    )

    run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.agent_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    tool: Mapped[str] = mapped_column(String(120), nullable=False)
    args: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=JSON_DEFAULT
    )
    args_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    preview_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    risk: Mapped[str] = mapped_column(
        String(16), nullable=False, default="low", server_default="low"
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class Approval(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "approvals"
    __table_args__ = (
        UniqueConstraint("proposal_id", name="uq_approvals_one_decision_per_proposal"),
        CheckConstraint("decision IN ('approved', 'rejected')", name="decision_valid"),
        {"schema": "ai"},
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.action_proposals.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    args_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reauth_used: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    note: Mapped[str | None] = mapped_column(String(400), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class ToolExecution(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "tool_executions"
    __table_args__ = (
        CheckConstraint("status IN ('ok', 'error', 'denied')", name="execution_status_valid"),
        Index("ix_tool_executions_run", "run_id", "created_at"),
        {"schema": "ai"},
    )

    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.action_proposals.id", ondelete="SET NULL"),
        nullable=True,
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ai.agent_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    tool: Mapped[str] = mapped_column(String(120), nullable=False)
    args_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class AgentModelAssignment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Logical-role → model routing (Phase 6). Roles share the one orchestrator;

    an assignment only changes which model is *suggested first* — permissions,
    approvals and the tool registry are untouched. ``fallback_chain`` holds
    qualified names (``provider:model_id``) in order; paid models in the chain
    are skipped (never called) while free-only mode is on.
    """

    __tablename__ = "agent_model_assignments"
    __table_args__ = (
        UniqueConstraint("role", name="uq_agent_assignment_role"),
        {"schema": "ai"},
    )

    role: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_name: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fallback_chain: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="SET NULL"), nullable=True
    )

    @property
    def qualified_name(self) -> str | None:
        if self.provider_name and self.model_id:
            return f"{self.provider_name}:{self.model_id}"
        return None


class ModelBenchmark(Base, UUIDPrimaryKeyMixin):
    """Recorded benchmark run. A benchmark against the fake provider proves the

    harness works; it never proves a hosted model is free or live.
    """

    __tablename__ = "model_benchmarks"
    __table_args__ = (
        Index("ix_model_benchmarks_model", "provider_name", "model_id", "created_at"),
        {"schema": "ai"},
    )

    provider_name: Mapped[str] = mapped_column(String(40), nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), nullable=False)
    suite: Mapped[str] = mapped_column(
        String(80), nullable=False, default="nexora-core-v1", server_default="nexora-core-v1"
    )
    score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    passed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
