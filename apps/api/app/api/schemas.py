"""Shared Pydantic contracts for auth, users, settings, and system endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    display_name: str
    role: str
    totp_enabled: bool
    created_at: datetime


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)
    totp_code: str | None = Field(default=None, max_length=8)


class LoginResponse(BaseModel):
    user: UserOut
    csrf_token: str
    expires_at: datetime
    mode: str
    autonomy_paused: bool


class SessionResponse(BaseModel):
    user: UserOut
    csrf_token: str
    mode: str
    autonomy_paused: bool
    session_expires_at: datetime


class SessionInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    user_agent: str | None
    current: bool = False


class ReauthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=1024)
    totp_code: str | None = Field(default=None, max_length=8)


class ReauthResponse(BaseModel):
    reauth_token: str
    expires_at: datetime


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


class TotpSetupResponse(BaseModel):
    secret: str
    otpauth_url: str


class TotpCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=6, max_length=6)


class TotpStatusResponse(BaseModel):
    enabled: bool


class SetupStatusResponse(BaseModel):
    setup_completed: bool


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    timezone: str
    locale: str
    theme: str
    currency: str
    units: str
    week_start: int
    daily_brief_time: time | None
    operating_mode: str
    autonomy_paused: bool
    updated_at: datetime


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=16)
    theme: str | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    units: str | None = None
    week_start: int | None = Field(default=None, ge=0, le=6)
    daily_brief_time: time | None = None
    operating_mode: str | None = None

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown IANA timezone") from exc
        return value

    @field_validator("theme")
    @classmethod
    def _valid_theme(cls, value: str | None) -> str | None:
        if value is not None and value not in {"system", "light", "dark"}:
            raise ValueError("theme must be system, light, or dark")
        return value

    @field_validator("operating_mode")
    @classmethod
    def _valid_mode(cls, value: str | None) -> str | None:
        if value is not None and value not in {"manual", "assisted", "autonomous"}:
            raise ValueError("operating_mode must be manual, assisted, or autonomous")
        return value

    @field_validator("units")
    @classmethod
    def _valid_units(cls, value: str | None) -> str | None:
        if value is not None and value not in {"metric", "imperial"}:
            raise ValueError("units must be metric or imperial")
        return value


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------


class DependencyStatus(BaseModel):
    status: str
    detail: str | None = None


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str
    uptime_seconds: float
    dependencies: dict[str, DependencyStatus]


class InfoResponse(BaseModel):
    app_name: str
    version: str
    environment: str
    deployment_scope: str
    features: dict[str, bool]


class MessageResponse(BaseModel):
    message: str


class ReadinessResponse(BaseModel):
    ready: bool
    version: str
    environment: str
    uptime_seconds: float
    database_primary: str
    neon_configured: bool
    free_only: bool
    migration_version: str | None = None
    expected_head: str | None = None
    dependencies: dict[str, DependencyStatus]
