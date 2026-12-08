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

    # ---- ai guardrails (used from Phase 3) ----
    ai_daily_budget_usd: float = Field(3.0, alias="AI_DAILY_BUDGET_USD", ge=0)
    ai_run_budget_usd: float = Field(0.25, alias="AI_RUN_BUDGET_USD", ge=0)
    ai_default_tier: Literal["fast", "standard", "reasoning"] = Field(
        "standard", alias="AI_DEFAULT_TIER"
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
    def session_cookie_name(self) -> str:
        """``__Host-`` prefix requires Secure + Path=/ + no Domain; only usable over TLS."""
        return "__Host-nexora_session" if self.session_cookie_secure else "nexora_session"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
