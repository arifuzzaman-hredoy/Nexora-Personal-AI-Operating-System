"""LLM call records and daily usage aggregation."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.providers.base import Usage
from app.modules.ai.models import LLMCall, UsageDaily


def utc_day(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(UTC).date()


async def record_call(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID | None,
    provider: str,
    model_id: str,
    purpose: str,
    usage: Usage,
    cost: Decimal,
    latency_ms: int,
    status: str = "ok",
    error_code: str | None = None,
) -> LLMCall:
    call = LLMCall(
        run_id=run_id,
        provider=provider,
        model_id=model_id,
        purpose=purpose,
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        cost_usd=cost,
        latency_ms=latency_ms,
        status=status,
        error_code=error_code,
    )
    db.add(call)
    await db.flush()
    if status == "ok":
        await add_daily(db, user_id=user_id, usage=usage, cost=cost)
    return call


async def add_daily(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    usage: Usage,
    cost: Decimal,
    calls: int = 1,
) -> None:
    day = utc_day()
    statement = pg_insert(UsageDaily).values(
        user_id=user_id,
        day=day,
        calls=calls,
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        cost_usd=cost,
    )
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[UsageDaily.user_id, UsageDaily.day],
            set_={
                "calls": UsageDaily.calls + calls,
                "prompt_tokens": UsageDaily.prompt_tokens + usage.prompt_tokens,
                "completion_tokens": UsageDaily.completion_tokens + usage.completion_tokens,
                "cost_usd": UsageDaily.cost_usd + cost,
            },
        )
    )


async def day_totals(db: AsyncSession, *, user_id: uuid.UUID) -> UsageDaily | None:
    return await db.get(UsageDaily, (user_id, utc_day()))


async def list_daily(
    db: AsyncSession, *, user_id: uuid.UUID, limit: int = 30
) -> list[UsageDaily]:
    rows = await db.scalars(
        select(UsageDaily)
        .where(UsageDaily.user_id == user_id)
        .order_by(UsageDaily.day.desc())
        .limit(max(1, min(limit, 365)))
    )
    return list(rows.all())
