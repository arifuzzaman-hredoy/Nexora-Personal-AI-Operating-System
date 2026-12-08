"""Typed, fail-fast application configuration.

Secrets are wrapped in ``SecretStr`` so they never appear in reprs, logs, or
error messages. Import ``get_settings`` everywhere; never read os.environ
directly.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        frozen=True,
    )

    # ---- app ----
    app_name: str = "NEXORA"
    version: str = "0.1.0"
    env: Literal["development", "test", "production"] = Field("development", alias="NEXORA_ENV")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    api_port: int = Field(8000, alias="API_PORT")
    allowed_origins_raw: str = Field("http://localhost:3000", alias="ALLOWED_ORIGINS")

    # ---- security ----
    master_key: SecretStr = Field(..., alias="NEXORA_MASTER_KEY")
    session_cookie_secure: bool = Field(False, alias="SESSION_COOKIE_SECURE")
    session_ttl_days: int = Field(7, alias="SESSION_TTL_DAYS", ge=1, le=30)
    session_absolute_days: int = Field(30, alias="SESSION_ABSOLUTE_DAYS", ge=1, le=365)
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    reauth_ttl_seconds: int = 300

    # ---- database ----
    database_url: SecretStr = Field(..., alias="DATABASE_URL")
    db_pool_size: int = 5
    db_max_overflow: int = 5

    # ---- ai guardrails ----
    ai_daily_budget_usd: float = Field(3.0, alias="AI_DAILY_BUDGET_USD", ge=0)
    ai_run_budget_usd: float = Field(0.25, alias="AI_RUN_BUDGET_USD", ge=0)
    ai_default_tier: Literal["fast", "standard", "reasoning"] = Field(
        "standard", alias="AI_DEFAULT_TIER"
    )
    ai_provider_mode: Literal["auto", "fake", "live"] = Field("auto", alias="AI_PROVIDER_MODE")
    ai_request_timeout_seconds: float = Field(
        60.0, alias="AI_REQUEST_TIMEOUT_SECONDS", ge=5, le=300
    )
    ai_max_retries: int = Field(2, alias="AI_MAX_RETRIES", ge=0, le=5)
    ai_messages_token_budget: int = Field(6000, alias="AI_MESSAGES_TOKEN_BUDGET", ge=500)
    ai_history_messages: int = Field(20, alias="AI_HISTORY_MESSAGES", ge=0, le=100)
    ai_max_plan_steps: int = Field(8, alias="AI_MAX_PLAN_STEPS", ge=1, le=20)
    ai_proposal_ttl_hours: int = Field(24, alias="AI_PROPOSAL_TTL_HOURS", ge=1, le=168)

    # ---- Phase 6 free-first cost policy (FREE AI FIRST; zero automatic paid spend) ----
    # Defaults lock paid providers off. Enabling paid spend requires an explicit
    # operator decision (all three) and is still blocked per-model by billing class.
    ai_free_only: bool = Field(True, alias="AI_FREE_ONLY")
    ai_paid_providers_enabled: bool = Field(False, alias="AI_PAID_PROVIDERS_ENABLED")
    ai_paid_fallback_enabled: bool = Field(False, alias="AI_PAID_FALLBACK_ENABLED")
    ai_max_paid_spend_usd: float = Field(0.0, alias="AI_MAX_PAID_SPEND_USD", ge=0)

    # ---- Phase 6 platform (Telegram credentials; voice provider selection) ----
    # Bot token may alternatively be stored encrypted as an integration
    # connection; the env value is the webhook deployment fallback.
    telegram_bot_token: SecretStr = Field(SecretStr(""), alias="TELEGRAM_BOT_TOKEN")
    telegram_webhook_secret: SecretStr = Field(SecretStr(""), alias="TELEGRAM_WEBHOOK_SECRET")
    voice_provider_mode: Literal["auto", "fake", "live"] = Field(
        "auto", alias="VOICE_PROVIDER_MODE"
    )
    # Neon-ready: pooled endpoints (``-pooler`` host) + ``sslmode=require`` in
    # DATABASE_URL are honoured as-is by the driver; this flag only documents
    # the operator's primary-database intent for status reporting.
    database_primary: Literal["local", "neon"] = Field("local", alias="DATABASE_PRIMARY")

    # ---- memory / embeddings ----
    embedding_provider: Literal["fake", "openai"] = Field("fake", alias="EMBEDDING_PROVIDER")
    embedding_model: str = Field("nexora-fake-embed-1", alias="EMBEDDING_MODEL")
    embedding_dimension: int = Field(384, alias="EMBEDDING_DIMENSION", ge=16, le=4096)
    memory_top_k: int = Field(8, alias="MEMORY_TOP_K", ge=1, le=50)
    memory_token_budget: int = Field(800, alias="MEMORY_TOKEN_BUDGET", ge=100)
    memory_hybrid_vector_weight: float = Field(
        0.65, alias="MEMORY_HYBRID_VECTOR_WEIGHT", ge=0, le=1
    )
    memory_semantic_threshold: float = Field(0.2, alias="MEMORY_SEMANTIC_THRESHOLD", ge=0, le=1)
    memory_dedup_threshold: float = Field(0.92, alias="MEMORY_DEDUP_THRESHOLD", ge=0, le=1)
    memory_conflict_threshold: float = Field(0.85, alias="MEMORY_CONFLICT_THRESHOLD", ge=0, le=1)

    # ---- computer control (Phase 5; explicit allowlists; off-safe defaults) ----
    computer_control_enabled: bool = Field(True, alias="NEXORA_COMPUTER_CONTROL_ENABLED")
    computer_allowed_directories_raw: str = Field("", alias="NEXORA_COMPUTER_ALLOWED_DIRECTORIES")
    browser_allowed_domains_raw: str = Field("", alias="NEXORA_BROWSER_ALLOWED_DOMAINS")
    computer_max_output_chars: int = Field(20000, alias="NEXORA_COMPUTER_MAX_OUTPUT")
    computer_command_timeout_seconds: float = Field(30.0, alias="NEXORA_COMPUTER_TIMEOUT")
    enable_scheduler: bool = Field(False, alias="NEXORA_ENABLE_SCHEDULER")

    # ---- features ----
    enable_metrics: bool = Field(False, alias="ENABLE_METRICS")
    enable_local_agent: bool = Field(False, alias="ENABLE_LOCAL_AGENT")
    deployment_scope: Literal["local", "cloud"] = Field("local", alias="DEPLOYMENT_SCOPE")

    @field_validator("master_key")
    @classmethod
    def _validate_master_key(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        try:
            decoded = base64.b64decode(raw, validate=True)
        except Exception as exc:
            raise ValueError(
                "NEXORA_MASTER_KEY must be base64-encoded (see docs/DEPLOYMENT_GUIDE.md)"
            ) from exc
        if len(decoded) != 32:
            raise ValueError("NEXORA_MASTER_KEY must decode to exactly 32 bytes")
        return value

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: SecretStr) -> SecretStr:
        url = value.get_secret_value()
        if not url.startswith("postgresql+psycopg://"):
            raise ValueError("DATABASE_URL must use the postgresql+psycopg:// scheme")
        if "CHANGE_ME" in url:
            raise ValueError("DATABASE_URL still contains the CHANGE_ME placeholder")
        return value

    @model_validator(mode="after")
    def _check_free_only_policy(self) -> Settings:
        """Free-only mode must make paid spend impossible, not merely unlikely."""
        if self.ai_free_only:
            if self.ai_paid_providers_enabled or self.ai_paid_fallback_enabled:
                raise ValueError(
                    "AI_FREE_ONLY=true forbids AI_PAID_PROVIDERS_ENABLED/AI_PAID_FALLBACK_ENABLED"
                )
            if self.ai_max_paid_spend_usd > 0:
                raise ValueError("AI_FREE_ONLY=true requires AI_MAX_PAID_SPEND_USD=0")
        elif self.ai_paid_fallback_enabled and not self.ai_paid_providers_enabled:
            raise ValueError("AI_PAID_FALLBACK_ENABLED requires AI_PAID_PROVIDERS_ENABLED")
        return self

    @model_validator(mode="after")
    def _check_production_hardening(self) -> Settings:
        if self.env == "production":
            if not self.session_cookie_secure:
                raise ValueError("SESSION_COOKIE_SECURE must be true in production")
            if any("localhost" in origin for origin in self.allowed_origins):
                raise ValueError("ALLOWED_ORIGINS must not contain localhost in production")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins_raw.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def is_neon_database(self) -> bool:
        """True when DATABASE_URL points at Neon (host only; never log the URL)."""
        url = self.database_url.get_secret_value()
        return "neon.tech" in url

    @property
    def paid_spend_allowed(self) -> bool:
        return (
            not self.ai_free_only
            and self.ai_paid_providers_enabled
            and self.ai_max_paid_spend_usd > 0
        )

    @property
    def session_cookie_name(self) -> str:
        """``__Host-`` prefix requires Secure + Path=/ + no Domain; only usable over TLS."""
        return "__Host-nexora_session" if self.session_cookie_secure else "nexora_session"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
