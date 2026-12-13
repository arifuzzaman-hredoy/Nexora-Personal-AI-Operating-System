# mypy: ignore-errors
"""Local Agent API (Mission 15): pairing, task queue, approvals, execution results.

Two surfaces share this module:

* Owner surface (``/computer/agent/...``) - session + CSRF authenticated.
  Pairs an agent device, creates tasks (Level 1 queues immediately; Level 2/3
  require explicit approval), lists/approves/rejects/cancels tasks.
* Agent surface (``/computer/agent/...`` with ``Authorization: Bearer``) -
  the paired Windows Local Agent heartbeats, atomically claims one queued task
  and submits the structured result. Only the SHA-256 of the device token is
  stored; revoked devices fail immediately.

The cloud never executes computer operations itself: it only records and
dispatches them to the authenticated local agent.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    AppSettings,
    CsrfProtected,
    CurrentSession,
    CurrentUser,
    DbSession,
    audit_actor,
    session_rate_limit,
)
from app.core.errors import NotFound, Unauthenticated, ValidationFailed
from app.db.base import utcnow
from app.modules.audit import service as audit
from app.modules.computer.agent_policy import (
    CAPABILITIES,
    DEFAULT_TASK_TTL_HOURS,
    MAX_TASK_ARGS_CHARS,
    level_for,
    validate_window_target_args,
)
from app.modules.computer.models import AgentTask
from app.modules.devices.models import Device
from app.modules.sessions import service as session_service

owner_router = APIRouter(prefix="/computer/agent", tags=["computer-agent"])
agent_router = APIRouter(prefix="/computer/agent", tags=["computer-agent"])

_ONLINE_WINDOW = timedelta(seconds=90)
# An agent task claimed but never reported within this window is marked failed
# (not retried) so a crashed agent cannot leave the queue stuck.
STALE_EXECUTING = timedelta(minutes=15)

# Task creation is a mutating owner action: cap it per session so a runaway
# loop (or a compromised page with the owner's CSRF token) cannot flood the
# agent queue.
TaskCreateRateLimit = Annotated[None, Depends(session_rate_limit("computer_task", 60))]


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    platform: str | None = Field(None, max_length=120)


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability: str = Field(min_length=1, max_length=80)
    args: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(None, max_length=120)


class PauseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paused: bool


class Heartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_version: str | None = Field(None, max_length=40)
    status: str | None = Field(None, max_length=24)


class TaskResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(pattern="^(completed|failed)$")
    result: dict[str, Any] | None = None
    error_code: str | None = Field(None, max_length=60)
    error_message: str | None = Field(None, max_length=2000)
    duration_ms: int | None = Field(None, ge=0)


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _task_out(row: AgentTask, *, agent_view: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(row.id),
        "capability": row.capability,
        "level": row.level,
        "status": row.status,
        "result": row.result,
        "error_code": row.error_code,
        "error_message": row.error_message,
        "attempt": row.attempt,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "claimed_at": row.claimed_at.isoformat() if row.claimed_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
    if agent_view:
        data["args"] = row.args
    else:
        data["args"] = row.args
        data["device_id"] = str(row.device_id) if row.device_id else None
        data["requested_by"] = row.requested_by
    return data


def _device_out(row: Device) -> dict[str, Any]:
    now = utcnow()
    online = bool(
        row.revoked_at is None
        and row.agent_token_hash
        and row.last_seen_at
        and now - row.last_seen_at <= _ONLINE_WINDOW
    )
    return {
        "id": str(row.id),
        "name": row.name,
        "kind": row.kind,
        "platform": row.platform,
        "paired": row.agent_token_hash is not None,
        "revoked": row.revoked_at is not None,
        "paused": row.agent_paused_at is not None,
        "online": online,
        "agent_version": row.agent_version,
        "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
        "last_ip": row.last_ip,
    }


# ---------------------------------------------------------------------------
# Agent authentication (Bearer device token; only the SHA-256 is stored)
# ---------------------------------------------------------------------------


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _authenticate_agent(db, authorization: str | None) -> Device:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Unauthenticated("Missing agent credentials")
    token = authorization[7:].strip()
    if not token.startswith("nxra_") or len(token) < 20:
        raise Unauthenticated("Invalid agent credentials")
    device = await db.scalar(
        select(Device).where(
            Device.agent_token_hash == _hash_token(token),
            Device.revoked_at.is_(None),
        )
    )
    if device is None:
        raise Unauthenticated("Invalid or revoked agent credentials")
    device.last_seen_at = utcnow()
    return device


# ---------------------------------------------------------------------------
# Owner surface
# ---------------------------------------------------------------------------


@owner_router.post("/pair", status_code=status.HTTP_201_CREATED)
async def pair_agent(
    payload: PairRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    """Create the agent identity. The plaintext token is returned exactly once."""
    token = "nxra_" + secrets.token_urlsafe(32)
    device = Device(
        user_id=user.id,
        name=payload.name,
        kind="desktop",
        platform=payload.platform,
        agent_token_hash=_hash_token(token),
        agent_capabilities={"capabilities": sorted(CAPABILITIES)},
    )
    db.add(device)
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="computer.agent.paired",
        outcome="allowed",
        target_type="device",
        target_id=str(device.id),
        level=2,
        meta={"name": payload.name},
    )
    await db.commit()
    return {
        "device": _device_out(device),
        # Shown once; store it in the local agent config file only.
        "agent_token": token,
        "api_base": settings.telegram_webhook_url.rsplit("/api/", 1)[0]
        if settings.telegram_webhook_url
        else None,
    }


@owner_router.get("/devices")
async def list_agent_devices(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.scalars(
                select(Device).where(Device.user_id == user.id).order_by(Device.created_at.desc())
            )
        ).all()
    )
    return [_device_out(row) for row in rows]


@owner_router.post("/devices/{device_id}/pause")
async def pause_agent(
    device_id: uuid.UUID,
    payload: PauseRequest,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    device = await db.scalar(
        select(Device).where(Device.id == device_id, Device.user_id == user.id)
    )
    if device is None:
        raise NotFound("device not found")
    device.agent_paused_at = None if not payload.paused else utcnow()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="computer.agent.paused" if payload.paused else "computer.agent.resumed",
        outcome="allowed",
        target_type="device",
        target_id=str(device.id),
        level=2,
    )
    await db.commit()
    return _device_out(device)


@owner_router.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
    _rate: TaskCreateRateLimit,
) -> dict[str, Any]:
    level = level_for(payload.capability)
    if level is None:
        raise ValidationFailed(f"Unknown capability: {payload.capability}")
    if len(str(payload.args)) > MAX_TASK_ARGS_CHARS:
        raise ValidationFailed("Task arguments are too large")
    try:
        payload.args = validate_window_target_args(payload.capability, payload.args or {})
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from exc
    if payload.idempotency_key:
        existing = await db.scalar(
            select(AgentTask).where(
                AgentTask.user_id == user.id,
                AgentTask.idempotency_key == payload.idempotency_key,
            )
        )
        if existing is not None:
            return _task_out(existing)

    device = await db.scalar(
        select(Device)
        .where(
            Device.user_id == user.id,
            Device.agent_token_hash.is_not(None),
            Device.revoked_at.is_(None),
            Device.agent_paused_at.is_(None),
        )
        .order_by(Device.last_seen_at.desc().nulls_last())
        .limit(1)
    )
    now = utcnow()
    row = AgentTask(
        user_id=user.id,
        device_id=device.id if device else None,
        capability=payload.capability,
        args=payload.args,
        level=level,
        status="queued" if level <= 1 else "pending_approval",
        idempotency_key=payload.idempotency_key,
        expires_at=now + timedelta(hours=DEFAULT_TASK_TTL_HOURS),
        requested_by="owner",
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError:
        # Concurrent request won the (user_id, idempotency_key) unique index.
        # Roll back and return the row that was actually committed.
        await db.rollback()
        existing = await db.scalar(
            select(AgentTask).where(
                AgentTask.user_id == user.id,
                AgentTask.idempotency_key == payload.idempotency_key,
            )
        )
        if existing is None:
            raise
        return _task_out(existing)
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="computer.task.created",
        outcome="allowed",
        target_type="computer_task",
        target_id=str(row.id),
        level=level,
        meta={"capability": payload.capability, "status": row.status},
    )
    await db.commit()
    return _task_out(row)


@owner_router.get("/tasks")
async def list_tasks(
    db: DbSession,
    user: CurrentUser,
    status_filter: str | None = Query(None, alias="status", max_length=24),
    limit: int = Query(50, ge=1, le=200),
) -> list[dict[str, Any]]:
    stmt = select(AgentTask).where(AgentTask.user_id == user.id)
    if status_filter:
        stmt = stmt.where(AgentTask.status == status_filter)
    rows = list((await db.scalars(stmt.order_by(AgentTask.created_at.desc()).limit(limit))).all())
    return [_task_out(row) for row in rows]


@owner_router.get("/tasks/{task_id}")
async def get_task(task_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    row = await db.scalar(
        select(AgentTask).where(AgentTask.id == task_id, AgentTask.user_id == user.id)
    )
    if row is None:
        raise NotFound("task not found")
    return _task_out(row)


async def _owned_task(db, user, task_id: uuid.UUID) -> AgentTask:
    row = await db.scalar(
        select(AgentTask).where(AgentTask.id == task_id, AgentTask.user_id == user.id)
    )
    if row is None:
        raise NotFound("task not found")
    return row


async def _transition(db, task: AgentTask, *, expected: set[str], new: str, user) -> AgentTask:
    result = await db.execute(
        update(AgentTask)
        .where(AgentTask.id == task.id, AgentTask.status.in_(expected))
        .values(status=new, updated_at=utcnow())
    )
    if result.rowcount != 1:
        await db.rollback()
        raise ValidationFailed(
            "Task is no longer in a state that allows this action", code="TASK_STATE_CONFLICT"
        )
    await db.refresh(task)
    return task


@owner_router.post("/tasks/{task_id}/approve")
async def approve_task(
    task_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    session: CurrentSession,
    _csrf: CsrfProtected,
    reauth_token: Annotated[str | None, Header(alias="X-Reauth-Token")] = None,
) -> dict[str, Any]:
    """Approve a pending task.

    Level 2 needs only the owner session (the UI shows the exact operation).
    Level 3 (delete/shutdown-class actions) additionally requires a fresh
    single-use re-authentication grant, consumed on success.
    """
    task = await _owned_task(db, user, task_id)
    if task.status != "pending_approval":
        raise ValidationFailed("Only pending proposals can be approved", code="TASK_STATE_CONFLICT")
    if task.expires_at is not None and task.expires_at <= utcnow():
        task.status = "expired"
        await db.commit()
        raise ValidationFailed("Proposal has expired", code="TASK_EXPIRED")
    if task.level >= 3:
        if not session_service.reauth_valid(session, reauth_token):
            await audit.record(
                db,
                actor_type="user",
                actor_id=audit_actor(user),
                action="computer.task.approval_denied",
                outcome="denied",
                target_type="computer_task",
                target_id=str(task.id),
                level=task.level,
                meta={"reason": "level3_requires_reauth"},
            )
            await db.commit()
            raise Unauthenticated(
                "Level 3 tasks require re-authentication", code="REAUTH_REQUIRED"
            )
        # A re-auth grant is single-use.
        session.reauth_token_hash = None
        session.reauth_expires_at = None
    task = await _transition(db, task, expected={"pending_approval"}, new="queued", user=user)
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="computer.task.approved",
        outcome="allowed",
        target_type="computer_task",
        target_id=str(task.id),
        level=task.level,
        meta={"capability": task.capability},
    )
    await db.commit()
    return _task_out(task)


@owner_router.post("/tasks/{task_id}/reject")
async def reject_task(
    task_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    task = await _owned_task(db, user, task_id)
    task = await _transition(db, task, expected={"pending_approval"}, new="rejected", user=user)
    await db.commit()
    return _task_out(task)


@owner_router.post("/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    task = await _owned_task(db, user, task_id)
    task = await _transition(
        db,
        task,
        expected={"pending_approval", "queued", "executing"},
        new="cancelled",
        user=user,
    )
    await db.commit()
    return _task_out(task)


# ---------------------------------------------------------------------------
# Agent surface (Bearer device token)
# ---------------------------------------------------------------------------


@agent_router.post("/heartbeat")
async def heartbeat(
    payload: Heartbeat,
    db: DbSession,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    device = await _authenticate_agent(db, authorization)
    if payload.agent_version:
        device.agent_version = payload.agent_version
    queued = len(
        (
            await db.execute(
                select(AgentTask.id).where(
                    AgentTask.device_id == device.id,
                    AgentTask.status == "queued",
                )
            )
        ).all()
    )
    await db.commit()
    return {
        "ok": True,
        "paused": device.agent_paused_at is not None,
        "queued": queued,
        "server_time": utcnow().isoformat(),
        "device_id": str(device.id),
    }


@agent_router.post("/poll")
async def poll_task(
    db: DbSession,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """Atomically claim one queued task (FOR UPDATE SKIP LOCKED).

    Overdue queued tasks are expired first. A paused agent receives nothing.
    """
    device = await _authenticate_agent(db, authorization)
    if device.agent_paused_at is not None:
        await db.commit()
        return {"ok": True, "paused": True, "task": None}

    now = utcnow()
    # A crashed/killed agent leaves tasks in ``executing`` forever; the owner
    # could neither see a final state nor create a replacement. After a
    # generous timeout we mark them failed (never re-queue: re-running an
    # unknown action could duplicate a side effect).
    stale = await db.execute(
        update(AgentTask)
        .where(
            AgentTask.user_id == device.user_id,
            AgentTask.status == "executing",
            AgentTask.claimed_at.is_not(None),
            AgentTask.claimed_at < now - STALE_EXECUTING,
        )
        .values(
            status="failed",
            error_code="TASK_STALE",
            error_message="Agent stopped reporting before returning a result",
            finished_at=now,
            updated_at=now,
        )
    )
    if stale.rowcount:
        await audit.record(
            db,
            actor_type="system",
            actor_id=f"local-agent:{device.id}",
            action="computer.task.reclaimed",
            outcome="failed",
            target_type="computer_device",
            target_id=str(device.id),
            level=1,
            meta={"count": stale.rowcount},
        )
    await db.execute(
        update(AgentTask)
        .where(
            AgentTask.user_id == device.user_id,
            AgentTask.status == "queued",
            AgentTask.expires_at.is_not(None),
            AgentTask.expires_at < now,
        )
        .values(status="expired", finished_at=now, updated_at=now)
    )

    candidate = (
        select(AgentTask.id)
        .where(
            AgentTask.device_id == device.id,
            AgentTask.status == "queued",
        )
        .order_by(AgentTask.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    claim = await db.execute(
        update(AgentTask)
        .where(AgentTask.id == candidate)
        .values(
            status="executing",
            claimed_at=now,
            attempt=AgentTask.attempt + 1,
            updated_at=now,
        )
        .returning(AgentTask.id)
    )
    claimed_id = claim.scalar_one_or_none()
    await db.commit()
    if claimed_id is None:
        return {"ok": True, "task": None}
    row = await db.get(AgentTask, claimed_id)
    return {"ok": True, "task": _task_out(row, agent_view=True)}


@agent_router.post("/tasks/{task_id}/result")
async def submit_result(
    task_id: uuid.UUID,
    payload: TaskResult,
    db: DbSession,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """Record the structured execution result exactly once."""
    device = await _authenticate_agent(db, authorization)
    task = await db.scalar(
        select(AgentTask).where(AgentTask.id == task_id, AgentTask.device_id == device.id)
    )
    if task is None:
        raise NotFound("task not found for this device")
    if task.status != "executing":
        # Duplicate deliveries and replays are acknowledged without re-running.
        return {"ok": True, "recorded": False, "status": task.status}
    task.status = payload.status
    task.result = payload.result
    task.error_code = payload.error_code
    task.error_message = payload.error_message
    task.finished_at = utcnow()
    await audit.record(
        db,
        actor_type="system",
        actor_id=f"local-agent:{device.id}",
        action="computer.task.result",
        outcome="allowed" if payload.status == "completed" else "failed",
        target_type="computer_task",
        target_id=str(task.id),
        level=task.level,
        meta={
            "capability": task.capability,
            "status": payload.status,
            "duration_ms": payload.duration_ms,
            "error_code": payload.error_code,
        },
    )
    await db.commit()
    return {"ok": True, "recorded": True, "status": task.status}
