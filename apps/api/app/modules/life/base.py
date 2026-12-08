# mypy: ignore-errors
"""Shared primitives for Phase 4 life-management domains.

Every domain module reuses the same conventions: UUID identifiers, ownership,
timestamps, status fields, audit events, memory linkage, notifications, and
analytics hooks. Nothing here bypasses authorization; services operate on an
owner-scoped session provided by authenticated API routes.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

LIFE_SCHEMA = "life"

JSON_DEFAULT = "{}"

SENSITIVITY_LEVELS = ("normal", "private", "sensitive")
STATUS_ACTIVE = "active"


class LifeEntity(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Abstract per-domain table root: UUID PK + owner + timestamps + meta."""

    __abstract__ = True

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("core.users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="active", server_default="active"
    )
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=JSON_DEFAULT
    )


async def audit_life(
    db,  # AsyncSession
    user_id: uuid.UUID,
    action: str,
    target_type: str,
    target_id: str,
    *,
    meta: dict[str, Any] | None = None,
    level: int = 0,
    actor_type: str = "user",
    outcome: str = "allowed",
) -> None:
    """Append a hash-chained audit event for a life-domain mutation."""
    from app.modules.audit import service as audit

    await audit.record(
        db,
        actor_type=actor_type,  # type: ignore[arg-type]
        actor_id=str(user_id),
        action=action,
        outcome=outcome,  # type: ignore[arg-type]
        target_type=target_type,
        target_id=target_id,
        level=level,
        meta=meta or {},
    )


async def notify(
    db,
    user_id: uuid.UUID,
    *,
    kind: str,
    title: str,
    body: str = "",
    domain: str,
    source_ref: str | None = None,
    priority: str = "normal",
    meta: dict[str, Any] | None = None,
) -> None:
    """Create an in-app notification (never sends anything externally)."""
    from app.modules.notifications.service import create_notification

    await create_notification(
        db,
        user_id=user_id,
        kind=kind,
        title=title[:300],
        body=body[:2000],
        domain=domain,
        source_ref=source_ref,
        priority=priority,
        meta=meta or {},
    )


async def remember(
    db,
    user,  # User
    settings,  # Settings
    *,
    category: str,
    content: str,
    source_ref: str,
    kind: str = "note",
    sensitivity: str = "normal",
    source_type: str = "integration",
    confidence: float | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    """Write a provenance-tracked *unverified* memory link; never grants trust.

    Failures (duplicates, blank content, embedding unavailability) never block
    the primary domain write. Retrieved memory stays untrusted context.
    """
    text = content.strip()
    if not text:
        return
    try:
        from app.ai.embeddings import resolve_embedding_provider
        from app.core.errors import Conflict
        from app.modules.memory.service import MemoryService

        provider = await resolve_embedding_provider(db, settings)
        service = MemoryService(db, user=user, settings=settings, provider=provider)
        await service.create(
            category=category,
            content=text[:8000],
            kind=kind if kind in _MEMORY_KINDS else "note",
            source_type=source_type,
            source_ref=source_ref,
            verification_status="unverified",
            sensitivity=sensitivity if sensitivity in SENSITIVITY_LEVELS else "normal",
            confidence=None if confidence is None else min(1.0, max(0.0, confidence)),
            metadata=meta or {},
        )
    except Conflict:
        pass
    except Exception:  # memory must never break the domain write
        import structlog

        structlog.get_logger("nexora.life").warning("memory_link_failed", category=category)


_MEMORY_KINDS = (
    "fact",
    "preference",
    "event",
    "decision",
    "conversation",
    "insight",
    "note",
    "goal",
    "document",
)


def pk() -> uuid.UUID:
    from app.core.ids import uuid7

    return uuid7()


def fk(target: str, *, ondelete: str = "CASCADE", nullable: bool = True) -> Any:
    return mapped_column(
        PGUUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), nullable=nullable
    )
