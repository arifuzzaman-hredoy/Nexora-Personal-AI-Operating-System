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
    # Optional Neon (or any remote) DSN. Used only when DATABASE_PRIMARY=neon,
    # so the local database stays the default until the operator flips one flag
    # after verifying the remote. Never logged; ``SecretStr`` keeps it out of
    # reprs and error payloads.
    neon_database_url: SecretStr | None = Field(None, alias="NEON_DATABASE_URL")
    database_primary: Literal["local", "neon"] = Field("local", alias="DATABASE_PRIMARY")
    db_pool_size: int = 5
    db_max_overflow: int = 5
    # Serverless (Vercel) must not keep per-instance pools open; ``null`` uses
    # NullPool and lets the Neon pooler do the pooling.
    db_pool_mode: Literal["pool", "null"] = Field("pool", alias="DB_POOL_MODE")
    # Slow-query instrumentation threshold (ms). Queries at/above this are
    # logged (statement text only, never parameters) and counted. 0 disables
    # slow-query logging; counters in /system/metrics still accumulate.
    db_slow_query_ms: float = Field(500.0, alias="DB_SLOW_QUERY_MS", ge=0)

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
    # Exact public URL registered with setWebhook. The app exposes this path as
    # an alias of /api/v1/integrations/telegram/webhook so both work.
    telegram_webhook_url: str = Field("", alias="TELEGRAM_WEBHOOK_URL")
    # Retention for the durable processed-update ledger (days). Rows older
    # than this are pruned opportunistically by the webhook handler (hourly
    # throttle, batched). 0 disables pruning. Telegram retries arrive within
    # hours, so the default comfortably exceeds any redelivery window.
    telegram_processed_retention_days: int = Field(
        90, alias="TELEGRAM_PROCESSED_RETENTION_DAYS", ge=0
    )

    # ---- Phase 6 free-tier provider keys (env fallback; encrypted DB wins) ----
    # Keys entered via Settings/AI Models are stored encrypted in the database.
    # These env values let a headless deployment provide the same keys without
    # touching the UI. Empty defaults are safe; no provider is enabled by a key.
    groq_api_key: SecretStr = Field(SecretStr(""), alias="GROQ_API_KEY")
    openrouter_api_key: SecretStr = Field(SecretStr(""), alias="OPENROUTER_API_KEY")
    cerebras_api_key: SecretStr = Field(SecretStr(""), alias="CEREBRAS_API_KEY")
    huggingface_api_key: SecretStr = Field(SecretStr(""), alias="HUGGINGFACE_API_KEY")
    github_models_token: SecretStr = Field(SecretStr(""), alias="GITHUB_MODELS_TOKEN")
    google_ai_studio_api_key: SecretStr = Field(
        SecretStr(""), alias="GOOGLE_AI_STUDIO_API_KEY"
    )
    voice_provider_mode: Literal["auto", "fake", "live"] = Field(
        "auto", alias="VOICE_PROVIDER_MODE"
    )
    # Neon-ready: pooled endpoints (``-pooler`` host) + ``sslmode=require`` in
    # DATABASE_URL are honoured as-is by the driver; ``DATABASE_PRIMARY``
    # (declared with the database fields) selects local vs NEON_DATABASE_URL.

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
    # Proactive scans are owner-opt-in and never run by default. When both this
    # and the scheduler are enabled, the worker runs one scan per owner user.
    enable_proactive_scan: bool = Field(False, alias="NEXORA_ENABLE_PROACTIVE_SCAN")
    # Step 5: Telegram delivery of high/urgent proactive suggestions is a
    # deployment-level opt-in AND a per-user opt-in (see delivery preferences);
    # both must be on before anything is sent. Default off (safe).
    proactive_telegram_delivery_enabled: bool = Field(
        False, alias="PROACTIVE_TELEGRAM_DELIVERY_ENABLED"
    )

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

    @field_validator("database_url", "neon_database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: object) -> object:
        """Accept the common ``postgresql://`` form and canonicalise the driver.

        Neon (and most dashboards) hand out ``postgresql://…``; the async
        engine requires the psycopg3 dialect prefix. Validation still rejects
        placeholders so a half-configured deployment fails fast.
        """
        if value is None:
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
        raw = raw.strip()
        if not raw:
            return None
        if raw.startswith("postgresql://"):
            raw = "postgresql+psycopg://" + raw[len("postgresql://") :]
        if not raw.startswith("postgresql+psycopg://"):
            raise ValueError("Database URLs must use the postgresql+psycopg:// scheme")
        if "CHANGE_ME" in raw:
            raise ValueError("Database URL still contains the CHANGE_ME placeholder")
        return raw

    @field_validator("telegram_webhook_url")
    @classmethod
    def _validate_webhook_url(cls, value: str) -> str:
        if value and not value.startswith("https://"):
            raise ValueError("TELEGRAM_WEBHOOK_URL must be an https:// URL")
        return value

    @model_validator(mode="after")
    def _check_primary_database(self) -> Settings:
        if self.database_primary == "neon" and self.neon_database_url is None:
            raise ValueError("DATABASE_PRIMARY=neon requires NEON_DATABASE_URL")
        return self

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
    def effective_database_url(self) -> str:
        """DSN the application actually uses (local by default, Neon when opted in)."""
        if self.database_primary == "neon" and self.neon_database_url is not None:
            return self.neon_database_url.get_secret_value()
        return self.database_url.get_secret_value()

    @property
    def is_neon_database(self) -> bool:
        """True when the effective DSN points at Neon (host only; never log the URL)."""
        return "neon.tech" in self.effective_database_url

    @property
    def telegram_configured(self) -> bool:
        return bool(
            self.telegram_bot_token.get_secret_value()
            and self.telegram_webhook_secret.get_secret_value()
        )

    def provider_env_key(self, provider: str) -> str | None:
        """Env-provided API key for a Phase 6 provider (None when unset).

        Encrypted database keys take precedence; this is the deployment
        fallback so a headless host never requires the settings UI.
        """
        field = {
            "groq": "groq_api_key",
            "openrouter": "openrouter_api_key",
            "cerebras": "cerebras_api_key",
            "huggingface": "huggingface_api_key",
            "github_models": "github_models_token",
            "google_ai_studio": "google_ai_studio_api_key",
        }.get(provider)
        if field is None:
            return None
        value = getattr(self, field).get_secret_value()
        return value or None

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
