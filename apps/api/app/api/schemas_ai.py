"""Pydantic contracts for chat, conversations, runs, approvals and AI config."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

OperatingModeLiteral = Literal["manual", "assisted", "autonomous"]


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


class ChatStreamRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=8000)
    # Accepted for API compatibility; the operating mode is a security setting
    # and is never taken from the request body.
    mode: OperatingModeLiteral | None = None
    model: str | None = Field(default=None, max_length=160)
    attachments: list[dict[str, Any]] = Field(default_factory=list, max_length=10)

    @field_validator("message")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value.strip()


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    mode: str
    pinned: bool
    token_count: int
    cost_usd: float
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    citations: list[dict[str, Any]]
    token_in: int
    token_out: int
    model_id: str | None
    created_at: datetime


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


class RunStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    kind: str
    tool: str | None
    status: str
    level: int | None
    output: dict[str, Any] | None
    error_code: str | None
    duration_ms: int | None
    created_at: datetime


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID | None
    trigger: str
    mode: str
    status: str
    intent: str | None
    packs: list[str]
    plan: dict[str, Any] | None
    warnings: list[str]
    error_code: str | None
    model_id: str | None
    token_in: int
    token_out: int
    cost_usd: float
    started_at: datetime
    finished_at: datetime | None
    created_at: datetime
    steps: list[RunStepOut] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------


class ProposalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    tool: str
    args: dict[str, Any]
    args_hash: str
    level: int
    status: str
    preview_md: str
    risk: str
    expires_at: datetime
    approved_at: datetime | None
    rejected_at: datetime | None
    executed_at: datetime | None
    result: dict[str, Any] | None
    error_code: str | None
    created_at: datetime


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=400)


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=400)


# ---------------------------------------------------------------------------
# Providers, models, tools, usage
# ---------------------------------------------------------------------------


class ProviderOut(BaseModel):
    name: str
    configured: bool
    is_enabled: bool
    base_url: str | None
    health_status: str
    last_checked_at: datetime | None
    key_hint: str | None
    model_count: int


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str | None = Field(default=None, max_length=512)
    base_url: str | None = Field(default=None, max_length=400)
    is_enabled: bool | None = None

    @field_validator("base_url")
    @classmethod
    def _valid_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith(("https://", "http://")):
            raise ValueError("base_url must be an http(s) URL")
        return value.rstrip("/")

    @field_validator("api_key")
    @classmethod
    def _key_length(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value == "":
            return value
        if len(value) < 8:
            raise ValueError("api_key looks too short")
        return value


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider_name: str
    model_id: str
    display_name: str
    context_window: int
    max_output: int
    supports_tools: bool
    supports_vision: bool
    supports_json: bool
    input_cost_per_mtok: float | None
    output_cost_per_mtok: float | None
    tier: str
    is_default: bool
    is_enabled: bool


class ModelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_cost_per_mtok: float | None = Field(default=None, ge=0, le=100_000)
    output_cost_per_mtok: float | None = Field(default=None, ge=0, le=100_000)
    tier: Literal["fast", "standard", "reasoning"] | None = None
    is_enabled: bool | None = None
    is_default: bool | None = None


class ToolOut(BaseModel):
    name: str
    pack: str
    description: str
    level: int
    mutating: bool
    requires_approval: bool
    is_enabled: bool
    input_schema: dict[str, Any]


class UsageDayOut(BaseModel):
    day: date
    calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


class UsageTotalsOut(BaseModel):
    calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


class UsageResponse(BaseModel):
    today: UsageDayOut
    last_30_days: list[UsageDayOut]
    totals_30_days: UsageTotalsOut
    daily_budget_usd: float
    run_budget_usd: float


class EmbeddingModelOption(BaseModel):
    provider: str
    model: str
    dimension: int
    requires_key: bool


class EmbeddingConfigOut(BaseModel):
    provider: str
    model: str
    dimension: int
    openai_configured: bool
    available_models: list[EmbeddingModelOption]
    indexed_counts: dict[str, int]


class EmbeddingConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["fake", "openai"]
    model: str = Field(min_length=1, max_length=120)


class EmbeddingReembedOut(BaseModel):
    provider: str
    model: str
    dimension: int
    memories_updated: int
    chunks_updated: int
