"""Action proposals, approvals, and approved execution.

Security invariants enforced here in addition to :mod:`app.ai.tools.registry`:

* A proposal is decided at most once (row lock + status transition).
* Approval and execution are bound to ``args_hash``; a database edit that
  changes the arguments is rejected as stale.
* Expired proposals cannot be approved.
* Rejection is final.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.hashing import preview_for, tool_args_hash
from app.ai.tools.base import ToolContext, ToolSpecification
from app.ai.tools.registry import tool_registry
from app.core.errors import Conflict, NotFound
from app.db.base import utcnow
from app.modules.ai.models import ActionProposal, AgentRun, Approval
from app.modules.audit import service as audit


async def create_proposal(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    run_id: uuid.UUID | None,
    conversation_id: uuid.UUID | None,
    spec: ToolSpecification,
    args: dict[str, Any],
    ttl_hours: int,
) -> ActionProposal:
    proposal = ActionProposal(
        run_id=run_id,
        conversation_id=conversation_id,
        user_id=user_id,
        tool=spec.name,
        args=args,
        args_hash=tool_args_hash(spec.name, args),
        level=int(spec.level),
        status="pending",
        preview_md=preview_for(spec.name, args),
        risk=spec.risk,
        expires_at=utcnow() + timedelta(hours=ttl_hours),
    )
    db.add(proposal)
    await db.flush()
    await audit.record(
        db,
        actor_type="agent",
        actor_id=str(user_id),
        action="ai.proposal.created",
        outcome="allowed",
        target_type="proposal",
        target_id=str(proposal.id),
        level=int(spec.level),
        run_id=str(run_id) if run_id else None,
        meta={"tool": spec.name, "args_hash": proposal.args_hash, "risk": proposal.risk},
    )
    return proposal


async def get_owned(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    proposal_id: uuid.UUID,
    lock: bool = False,
) -> ActionProposal:
    stmt = select(ActionProposal).where(
        ActionProposal.id == proposal_id, ActionProposal.user_id == user_id
    )
    if lock:
        stmt = stmt.with_for_update()
    proposal = await db.scalar(stmt)
    if proposal is None:
        raise NotFound("Proposal not found")
    return proposal


async def list_pending(
    db: AsyncSession, *, user_id: uuid.UUID, limit: int = 50
) -> list[ActionProposal]:
    await expire_stale(db, user_id=user_id)
    rows = await db.scalars(
        select(ActionProposal)
        .where(ActionProposal.user_id == user_id, ActionProposal.status == "pending")
        .order_by(ActionProposal.created_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    return list(rows.all())


async def expire_stale(db: AsyncSession, *, user_id: uuid.UUID | None = None) -> int:
    now = utcnow()
    stmt = (
        update(ActionProposal)
        .where(ActionProposal.status == "pending", ActionProposal.expires_at <= now)
        .values(status="expired")
    )
    if user_id is not None:
        stmt = stmt.where(ActionProposal.user_id == user_id)
    result = await db.execute(stmt)
    count = int(getattr(result, "rowcount", 0) or 0)
    if count:
        await audit.record(
            db,
            actor_type="system",
            actor_id="proposal-expiry",
            action="ai.proposal.expired",
            outcome="allowed",
            target_type="proposal",
            target_id="batch",
            meta={"count": count},
        )
    return count


async def approve(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    proposal_id: uuid.UUID,
    reauth_used: bool,
    note: str | None = None,
) -> ActionProposal:
    proposal = await get_owned(db, user_id=user_id, proposal_id=proposal_id, lock=True)
    if proposal.status != "pending":
        raise Conflict("This proposal is no longer pending", code="PROPOSAL_NOT_PENDING")
    if proposal.expires_at <= utcnow():
        proposal.status = "expired"
        await db.flush()
        raise Conflict("This proposal has expired", code="PROPOSAL_EXPIRED")
    if tool_args_hash(proposal.tool, proposal.args) != proposal.args_hash:
        proposal.status = "failed"
        proposal.error_code = "PROPOSAL_STALE"
        await db.flush()
        await audit.record(
            db,
            actor_type="user",
            actor_id=str(user_id),
            action="ai.proposal.stale",
            outcome="denied",
            target_type="proposal",
            target_id=str(proposal.id),
            level=proposal.level,
            run_id=str(proposal.run_id) if proposal.run_id else None,
            meta={"tool": proposal.tool},
        )
        raise Conflict(
            "Underlying action changed since the proposal was created", code="PROPOSAL_STALE"
        )

    db.add(
        Approval(
            proposal_id=proposal.id,
            user_id=user_id,
            decision="approved",
            args_hash=proposal.args_hash,
            reauth_used=reauth_used,
            note=(note or "")[:400] or None,
        )
    )
    proposal.status = "approved"
    proposal.approved_at = utcnow()
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user_id),
        action="ai.proposal.approved",
        outcome="allowed",
        target_type="proposal",
        target_id=str(proposal.id),
        level=proposal.level,
        run_id=str(proposal.run_id) if proposal.run_id else None,
        meta={
            "tool": proposal.tool,
            "args_hash": proposal.args_hash,
            "reauth_used": reauth_used,
        },
    )
    return proposal


async def reject(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    proposal_id: uuid.UUID,
    note: str | None = None,
) -> ActionProposal:
    proposal = await get_owned(db, user_id=user_id, proposal_id=proposal_id, lock=True)
    if proposal.status != "pending":
        raise Conflict("This proposal is no longer pending", code="PROPOSAL_NOT_PENDING")
    db.add(
        Approval(
            proposal_id=proposal.id,
            user_id=user_id,
            decision="rejected",
            args_hash=proposal.args_hash,
            reauth_used=False,
            note=(note or "")[:400] or None,
        )
    )
    proposal.status = "rejected"
    proposal.rejected_at = utcnow()
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user_id),
        action="ai.proposal.rejected",
        outcome="allowed",
        target_type="proposal",
        target_id=str(proposal.id),
        level=proposal.level,
        run_id=str(proposal.run_id) if proposal.run_id else None,
        meta={"tool": proposal.tool, "args_hash": proposal.args_hash},
    )
    return proposal


async def execute_approved(
    db: AsyncSession, *, ctx: ToolContext, proposal: ActionProposal
) -> ActionProposal:
    """Execute exactly the approved action. Caller holds the row lock and commits."""
    if proposal.status != "approved":
        raise Conflict("Proposal is not approved", code="PROPOSAL_NOT_APPROVED")
    if tool_args_hash(proposal.tool, proposal.args) != proposal.args_hash:
        proposal.status = "failed"
        proposal.error_code = "PROPOSAL_STALE"
        await db.flush()
        await audit.record(
            db,
            actor_type="agent",
            actor_id=str(ctx.user.id),
            action="ai.proposal.executed",
            outcome="denied",
            target_type="proposal",
            target_id=str(proposal.id),
            level=proposal.level,
            run_id=str(proposal.run_id) if proposal.run_id else None,
            meta={"tool": proposal.tool, "error_code": "PROPOSAL_STALE"},
        )
        raise Conflict(
            "Underlying action changed since the proposal was created", code="PROPOSAL_STALE"
        )

    outcome = await tool_registry.invoke(
        ctx,
        proposal.tool,
        proposal.args,
        proposal=proposal,
        approved=True,
    )
    proposal.executed_at = utcnow()
    audit_outcome: Literal["allowed", "denied", "failed"]
    if outcome.status == "ok":
        proposal.status = "executed"
        proposal.result = outcome.result
        proposal.error_code = None
        audit_outcome = "allowed"
    else:
        proposal.status = "failed"
        proposal.error_code = outcome.error_code or "TOOL_FAILED"
        proposal.result = None
        audit_outcome = "denied" if outcome.status == "denied" else "failed"
    await db.flush()
    await audit.record(
        db,
        actor_type="agent",
        actor_id=str(ctx.user.id),
        action="ai.proposal.executed",
        outcome=audit_outcome,
        target_type="proposal",
        target_id=str(proposal.id),
        level=proposal.level,
        run_id=str(proposal.run_id) if proposal.run_id else None,
        meta={
            "tool": proposal.tool,
            "args_hash": proposal.args_hash,
            "error_code": proposal.error_code,
        },
    )
    if proposal.run_id is not None:
        run = await db.get(AgentRun, proposal.run_id)
        if run is not None and run.status == "awaiting_approval":
            run.status = "completed"
            run.finished_at = utcnow()
            await db.flush()
    return proposal
