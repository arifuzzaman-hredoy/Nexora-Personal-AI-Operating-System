# mypy: ignore-errors
"""Reusable external-ecosystem integration framework (schema ``integrations``).

Provider adapters implement read-only functionality first; write operations
require explicit per-action user approval through the tool registry + approval
system. Tokens are AES-256-GCM encrypted at rest; no plaintext secrets are
returned by any API; users never paste secrets into chat; credential
configuration happens on authenticated Settings pages.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

S = "integrations"

PROVIDER_NAMES = (
    "google_calendar",
    "gmail",
    "google_drive",
    "github",
    "linkedin",
    "cloudflare",
    "aws",
    "vercel",
    "telegram",
)

AUTH_STRATEGIES = ("oauth2", "oauth2_pkce", "api_token", "service_account", "none", "mock")

CONNECTION_STATUSES = ("connected", "disconnected", "error", "mocked", "pending", "revoked")


class IntegrationConnection(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "connections"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "provider", "account_label", name="uq_integration_conn_account"
        ),
        Index("ix_integration_conn_user", "user_id", "provider", "status"),
        {"schema": S},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    account_label: Mapped[str] = mapped_column(String(120), nullable=False, default="default")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="disconnected", server_default="disconnected"
    )
    auth_strategy: Mapped[str] = mapped_column(
        String(32), nullable=False, default="oauth2", server_default="oauth2"
    )
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    granted_scopes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    token_enc: Mapped[bytes | None] = mapped_column(nullable=True)
    refresh_token_enc: Mapped[bytes | None] = mapped_column(nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    account_email: Mapped[str | None] = mapped_column(
        String(320), nullable=True
    )  # account *metadata*, not a secret
    account_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    last_health_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_health_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="unknown", server_default="unknown"
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sync_state: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    sync_cursor: Mapped[str | None] = mapped_column(String(400), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default="{}"
    )

    def __repr__(self) -> str:  # never include token material
        return f"<IntegrationConnection {self.provider} {self.status}>"


class IntegrationSyncRun(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "sync_runs"
    __table_args__ = (
        Index("ix_integration_sync_conn", "connection_id", "started_at"),
        Index("ix_integration_sync_user", "user_id", "started_at"),
        {"schema": S},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.connections.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="running", server_default="running"
    )
    items_synced: Mapped[int] = mapped_column(nullable=False, default=0, server_default="0")  # int
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default="{}"
    )


class TelegramLink(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Authorized Telegram identity ↔ NEXORA owner mapping (Phase 6).

    Only linked ``telegram_user_id`` values may drive the bot. Unlinked users
    receive a polite refusal and can never read data or trigger actions.
    """

    __tablename__ = "telegram_links"
    __table_args__ = (
        UniqueConstraint("telegram_user_id", name="uq_telegram_link_user"),
        Index("ix_telegram_link_owner", "user_id", "revoked_at"),
        {"schema": S},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:  # never expose ids in logs beyond operator views
        return f"<TelegramLink revoked={self.revoked_at is not None}>"


class TelegramLinkCode(Base, UUIDPrimaryKeyMixin):
    """One-time, hashed, short-lived linking codes minted from the web UI."""

    __tablename__ = "telegram_link_codes"
    __table_args__ = ({"schema": S},)

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TelegramProcessedUpdate(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Durable Telegram webhook update ledger (Phase 3.5 finalization).

    Telegram retries deliver the same update_id; the durable ledger enforces
    exactly-once processing semantics across restarts and instances. The unique
    constraint on update_id is the source of truth for deduplication.
    """

    __tablename__ = "telegram_processed_updates"
    __table_args__ = (
        UniqueConstraint("update_id", name="uq_telegram_update_id"),
        Index("ix_telegram_update_processed_at", "processed_at"),
        {"schema": S},
    )

    update_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
