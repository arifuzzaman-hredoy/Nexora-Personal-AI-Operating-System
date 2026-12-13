"""Conversation and message persistence with strict ownership checks."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.db.base import utcnow
from app.modules.ai.models import Conversation, Message


async def create(db: AsyncSession, *, user_id: uuid.UUID, title: str, mode: str) -> Conversation:
    conversation = Conversation(
        user_id=user_id,
        title=title.strip()[:200] or "New conversation",
        mode=mode,
        last_message_at=utcnow(),
    )
    db.add(conversation)
    await db.flush()
    return conversation


async def get_owned(
    db: AsyncSession, *, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation:
    conversation = await db.get(Conversation, conversation_id)
    if (
        conversation is None
        or conversation.user_id != user_id
        or conversation.archived_at is not None
    ):
        raise NotFound("Conversation not found")
    return conversation


async def list_for_user(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    cursor: datetime | None = None,
    limit: int = 30,
) -> list[Conversation]:
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == user_id, Conversation.archived_at.is_(None))
        .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.created_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    if cursor is not None:
        stmt = stmt.where(Conversation.last_message_at < cursor)
    return list((await db.scalars(stmt)).all())


async def list_messages(
    db: AsyncSession, *, conversation_id: uuid.UUID, limit: int = 100
) -> list[Message]:
    rows = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
        .limit(max(1, min(limit, 500)))
    )
    return list(rows.all())


async def recent_messages(
    db: AsyncSession, *, conversation_id: uuid.UUID, limit: int = 40
) -> list[Message]:
    """Most recent messages (chronological order) for context assembly."""
    rows = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(max(1, min(limit, 200)))
    )
    return list(reversed(rows.all()))


async def append_message(
    db: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    role: str,
    content: str,
    run_id: uuid.UUID | None = None,
    citations: list[dict[str, object]] | None = None,
    token_in: int = 0,
    token_out: int = 0,
    model_id: str | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        run_id=run_id,
        role=role,
        content=content,
        citations=citations or [],
        token_in=token_in,
        token_out=token_out,
        model_id=model_id,
    )
    db.add(message)
    await db.flush()
    return message


async def archive(
    db: AsyncSession, *, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation:
    conversation = await get_owned(db, user_id=user_id, conversation_id=conversation_id)
    conversation.archived_at = utcnow()
    await db.flush()
    return conversation


async def record_usage(
    db: AsyncSession,
    *,
    conversation: Conversation,
    token_in: int,
    token_out: int,
    cost: Decimal,
) -> None:
    conversation.token_count += token_in + token_out
    conversation.cost_usd = (conversation.cost_usd or Decimal("0")) + cost
    await db.flush()


async def count_for_user(db: AsyncSession, user_id: uuid.UUID) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(Conversation)
            .where(Conversation.user_id == user_id, Conversation.archived_at.is_(None))
        )
        or 0
    )
