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
    # Foreground window reported by the owner's local PC bridge
    # (GET 127.0.0.1:8765/context): {title, process, hwnd, pid}. Sanitized
    # again in the orchestrator before it reaches any prompt.
    active_window: dict[str, Any] | None = None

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
    billing_class: str = "unknown"
    hosting: str = "hosted"
    data_policy_note: str | None = None
    free_tier_note: str | None = None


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
    billing: str = "unknown"
    hosting: str = "hosted"
    supports_coding: bool = False
    supports_reasoning: bool = False
    supports_audio: bool = False
    supports_embedding: bool = False
    rate_limits: dict[str, Any] = {}
    quota_note: str | None = None
    last_verified_at: datetime | None = None
    avg_latency_ms: int | None = None
    is_verified_free: bool = False


class ModelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_name: str = Field(min_length=1, max_length=40)
    model_id: str = Field(min_length=1, max_length=120)
    display_name: str = Field(min_length=1, max_length=120)
    context_window: int = Field(default=32_768, ge=1, le=4_000_000)
    max_output: int = Field(default=8_192, ge=1, le=1_000_000)
    supports_tools: bool = True
    supports_vision: bool = False
    supports_json: bool = True
    supports_coding: bool = False
    supports_reasoning: bool = False
    supports_audio: bool = False
    supports_embedding: bool = False
    billing: Literal["free_local", "free_tier", "paid", "unknown"] = "unknown"
    hosting: Literal["hosted", "local"] = "hosted"
    tier: Literal["fast", "standard", "reasoning"] = "standard"
    is_enabled: bool = True
    quota_note: str | None = Field(default=None, max_length=400)


class ModelUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_cost_per_mtok: float | None = Field(default=None, ge=0, le=100_000)
    output_cost_per_mtok: float | None = Field(default=None, ge=0, le=100_000)
    tier: Literal["fast", "standard", "reasoning"] | None = None
    is_enabled: bool | None = None
    is_default: bool | None = None
    billing: Literal["free_local", "free_tier", "paid", "unknown"] | None = None
    hosting: Literal["hosted", "local"] | None = None
    supports_coding: bool | None = None
    supports_reasoning: bool | None = None
    supports_audio: bool | None = None
    supports_embedding: bool | None = None
    quota_note: str | None = Field(default=None, max_length=400)


class AgentAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    provider_name: str | None
    model_id: str | None
    fallback_chain: list[str]
    is_enabled: bool


class AgentAssignmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_name: str | None = Field(default=None, max_length=40)
    model_id: str | None = Field(default=None, max_length=120)
    fallback_chain: list[str] = Field(default_factory=list, max_length=10)
    is_enabled: bool = True


class BenchmarkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider_name: str
    model_id: str
    suite: str
    score: float | None
    passed: bool
    latency_ms: int | None
    detail: dict[str, Any]
    created_at: datetime


class FreePolicyOut(BaseModel):
    free_only: bool
    paid_providers_enabled: bool
    paid_fallback_enabled: bool
    max_paid_spend_usd: float
    paid_spend_allowed: bool
    routable_models: list[str]
    blocked_models: list[str]
    note: str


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


# ---------------------------------------------------------------------------
# Vision (Step 4): explicit still frames from camera / screen share
# ---------------------------------------------------------------------------

VisionSourceLiteral = Literal["camera", "screen"]
VisionLanguageLiteral = Literal["auto", "bn-BD", "en-US"]
SoulPersonalityLiteral = Literal["friendly", "focused", "creative", "calm", "professional"]
SoulToneLiteral = Literal["warm", "formal", "casual", "direct", "playful"]


class VisionAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # PNG/JPEG/WEBP as a data URL or raw base64. The 4 MB cap is enforced on
    # the decoded bytes in the service (magic-byte sniffed); this length cap
    # only bounds the JSON payload itself.
    image_base64: str = Field(min_length=16, max_length=6_000_000)
    prompt: str | None = Field(default=None, max_length=1000)
    source: VisionSourceLiteral = "camera"
    language: VisionLanguageLiteral = "auto"


class VisionAnalyzeOut(BaseModel):
    analysis: str
    source: str
    language: str
    provider: str
    model_id: str
    mode: Literal["live", "fake", "mock"]
    media_type: str
    image_bytes: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float = 0.0


# ---------------------------------------------------------------------------
# SOUL preset + daily briefing (Step 4)
# ---------------------------------------------------------------------------


class SoulOut(BaseModel):
    personality: SoulPersonalityLiteral
    tone: SoulToneLiteral
    language: VisionLanguageLiteral
    is_custom: bool
    updated_at: datetime | None = None


class SoulUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    personality: SoulPersonalityLiteral
    tone: SoulToneLiteral
    language: VisionLanguageLiteral


class HeadlineOut(BaseModel):
    title: str
    url: str
    source: str
    published_at: str | None = None


class HeadlinesOut(BaseModel):
    items: list[HeadlineOut]
    generated_at: datetime
    cached: bool


class TodayTaskOut(BaseModel):
    id: uuid.UUID
    title: str
    priority: str
    status: str
    deadline: datetime | None = None
    overdue: bool = False
