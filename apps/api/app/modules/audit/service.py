"""Audit service: tamper-evident append-only writes and chain verification."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger, redact, request_id_var
from app.db.base import utcnow
from app.modules.audit.models import AuditLog

logger = get_logger("nexora.audit")

ActorType = Literal["user", "agent", "system", "device"]
Outcome = Literal["allowed", "denied", "failed"]

_CHAIN_LOCK_KEY = 0x4E45584F  # "NEXO" - advisory lock namespace for this chain


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False
    )


def compute_row_hash(prev_hash: str | None, payload: dict[str, Any]) -> str:
    material = (prev_hash or "") + _canonical(payload)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _payload(
    *,
    occurred_at: datetime,
    actor_type: str,
    actor_id: str,
    action: str,
    target_type: str | None,
    target_id: str | None,
    level: int,
    outcome: str,
    request_id: str | None,
    run_id: str | None,
    meta: dict[str, Any],
) -> dict[str, Any]:
    return {
        # Normalize to UTC: PostgreSQL returns timestamptz in the session's
        # timezone, and the hash must be identical before and after a round-trip.
        "occurred_at": occurred_at.astimezone(UTC).isoformat(),
        "actor_type": actor_type,
        "actor_id": actor_id,
        "action": action,
        "target_type": target_type,
        "target_id": target_id,
        "level": level,
        "outcome": outcome,
        "request_id": request_id,
        "run_id": run_id,
        "metadata": meta,
    }


async def record(
    db: AsyncSession,
    *,
    actor_type: ActorType,
    actor_id: str,
    action: str,
    outcome: Outcome,
    target_type: str | None = None,
    target_id: str | None = None,
    level: int = 0,
    meta: dict[str, Any] | None = None,
    run_id: str | None = None,
) -> AuditLog:
    """Append one audit row, chaining it to the previous row's hash.

    Callers must commit. Writes are serialized with a transaction-scoped
    advisory lock so concurrent requests cannot fork the chain.
    """
    await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _CHAIN_LOCK_KEY})
    prev_hash = await db.scalar(select(AuditLog.row_hash).order_by(AuditLog.id.desc()).limit(1))

    occurred_at = utcnow()
    safe_meta = redact(meta or {})
    payload = _payload(
        occurred_at=occurred_at,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        level=level,
        outcome=outcome,
        request_id=request_id_var.get(),
        run_id=run_id,
        meta=safe_meta,
    )
    row = AuditLog(
        occurred_at=occurred_at,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        level=level,
        outcome=outcome,
        request_id=request_id_var.get(),
        run_id=run_id,
        meta=safe_meta,
        prev_hash=prev_hash,
        row_hash=compute_row_hash(prev_hash, payload),
    )
    db.add(row)
    await db.flush()
    return row


async def verify_chain(db: AsyncSession, *, limit: int = 10_000) -> tuple[bool, int, int | None]:
    """Recompute the chain. Returns (ok, checked_rows, first_bad_id)."""
    result = await db.scalars(
        select(AuditLog).order_by(AuditLog.id.asc()).limit(limit)
    )
    rows = list(result)
    prev: str | None = None
    for row in rows:
        payload = _payload(
            occurred_at=row.occurred_at,
            actor_type=row.actor_type,
            actor_id=row.actor_id,
            action=row.action,
            target_type=row.target_type,
            target_id=row.target_id,
            level=row.level,
            outcome=row.outcome,
            request_id=row.request_id,
            run_id=row.run_id,
            meta=row.meta,
        )
        expected = compute_row_hash(row.prev_hash, payload)
        if row.prev_hash != prev or row.row_hash != expected:
            logger.error("audit_chain_broken", audit_id=row.id)
            return False, len(rows), row.id
        prev = row.row_hash
    return True, len(rows), None
