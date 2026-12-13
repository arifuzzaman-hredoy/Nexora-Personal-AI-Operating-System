# mypy: ignore-errors
"""Phase 5 workflow + scheduling + proactive API."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import (
    AppSettings,
    CsrfProtected,
    CurrentSession,
    CurrentUser,
    DbSession,
    session_rate_limit,
)
from app.core.errors import Unauthenticated, ValidationFailed
from app.modules.integrations import telegram_service
from app.modules.life.base import audit_life
from app.modules.proactive import service as proactive_service
from app.modules.sessions import service as session_service
from app.modules.workflows import scheduler, service

router = APIRouter(prefix="/workflows", tags=["workflows"])

WorkflowRateLimit = Annotated[None, session_rate_limit("workflow", 60)]


class WorkflowCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=300)
    description: str = Field("", max_length=2000)
    definition: dict[str, Any]
    version: int = Field(1, ge=1)


class WorkflowUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, max_length=300)
    description: str | None = Field(None, max_length=2000)
    definition: dict[str, Any] | None = None
    status: str | None = Field(None, pattern="^(draft|active|disabled|archived)$")


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: dict[str, Any] = Field(default_factory=dict)


class CheckpointDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(None, max_length=400)


class ScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=300)
    workflow_id: uuid.UUID | None = None
    workflow_template: str | None = Field(None, max_length=120)
    schedule_type: str = Field("interval", pattern="^(once|interval|cron|event)$")
    run_at: str | None = None
    interval_seconds: int | None = Field(None, ge=30, le=31_536_000)
    cron: str | None = Field(None, max_length=120)
    event_name: str | None = Field(None, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)
    max_runs: int | None = Field(None, ge=1)


class EventTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payload: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Definitions
# ---------------------------------------------------------------------------


@router.post("/definitions", status_code=201)
async def create_definition(
    payload: WorkflowCreate, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await service.create_definition(
        db,
        user_id=user.id,
        name=payload.name,
        definition=payload.definition,
        description=payload.description,
        version=payload.version,
    )
    await db.commit()
    return {"id": str(row.id), "name": row.name, "version": row.version, "status": row.status}


@router.get("/definitions")
async def list_definitions(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    rows = await service.list_definitions(db, user_id=user.id)
    return [
        {
            "id": str(row.id),
            "name": row.name,
            "description": row.description,
            "version": row.version,
            "status": row.status,
            "is_template": row.is_template,
            "definition": row.definition,
        }
        for row in rows
    ]


@router.get("/definitions/{workflow_id}")
async def get_definition(
    workflow_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    from sqlalchemy import select

    from app.core.errors import NotFound
    from app.modules.workflows.models import WorkflowDefinition

    row = await db.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.id == workflow_id, WorkflowDefinition.user_id == user.id
        )
    )
    if row is None:
        raise NotFound("workflow not found")
    return {
        "id": str(row.id),
        "name": row.name,
        "description": row.description,
        "version": row.version,
        "status": row.status,
        "definition": row.definition,
    }


@router.patch("/definitions/{workflow_id}")
async def update_definition(
    workflow_id: uuid.UUID,
    payload: WorkflowUpdate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    from sqlalchemy import select

    from app.core.errors import NotFound
    from app.modules.workflows.models import WorkflowDefinition

    row = await db.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.id == workflow_id, WorkflowDefinition.user_id == user.id
        )
    )
    if row is None:
        raise NotFound("workflow not found")
    data = payload.model_dump(exclude_unset=True)
    if "definition" in data and data["definition"] is not None:
        ordered = service.validate_definition(data["definition"])
        data["definition"] = {"steps": [step.model_dump(mode="json") for step in ordered]}
    for name, value in data.items():
        setattr(row, name, value)
    if payload.definition is not None:
        row.version += 1
    await db.flush()
    await audit_life(db, user.id, "workflow.definition.updated", "workflow", str(row.id))
    await db.commit()
    return {"id": str(row.id), "version": row.version, "status": row.status}


@router.delete("/definitions/{workflow_id}", status_code=204)
async def archive_definition(
    workflow_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> None:
    from sqlalchemy import select

    from app.core.errors import NotFound
    from app.modules.workflows.models import WorkflowDefinition

    row = await db.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.id == workflow_id, WorkflowDefinition.user_id == user.id
        )
    )
    if row is None:
        raise NotFound("workflow not found")
    row.status = "archived"
    await db.flush()
    await audit_life(db, user.id, "workflow.definition.archived", "workflow", str(workflow_id))
    await db.commit()


# ---------------------------------------------------------------------------
# Templates + runs
# ---------------------------------------------------------------------------


@router.get("/templates")
async def templates(user: CurrentUser) -> list[dict[str, Any]]:
    from app.modules.workflows.templates import list_templates

    return list_templates()


@router.post("/templates/{name}/run", status_code=201)
async def run_template(
    name: str,
    payload: RunRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    return await service.run_template(
        db, user=user, name=name, input=payload.input, settings=settings, trigger="template"
    )


@router.post("/definitions/{workflow_id}/run", status_code=201)
async def run_definition(
    workflow_id: uuid.UUID,
    payload: RunRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    return await service.run_definition(
        db,
        user=user,
        workflow_id=workflow_id,
        input=payload.input,
        settings=settings,
        trigger="api",
    )


@router.get("/executions")
async def list_executions(
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(None, max_length=24),
    limit: int = Query(50, ge=1, le=100),
) -> list[dict[str, Any]]:
    rows = await service.list_executions(db, user_id=user.id, status=status, limit=limit)
    return [
        {
            "id": str(row.id),
            "workflow_name": row.workflow_name,
            "status": row.status,
            "started_at": row.started_at.isoformat(),
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
            "error": row.error,
        }
        for row in rows
    ]


@router.get("/executions/{execution_id}")
async def get_execution(
    execution_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    return await service.get_execution_detail(db, user_id=user.id, execution_id=execution_id)


@router.post("/executions/{execution_id}/cancel")
async def cancel(
    execution_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    return await service.cancel_execution(db, user_id=user.id, execution_id=execution_id)


@router.post("/executions/{execution_id}/pause")
async def pause(
    execution_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    return await service.pause_execution(db, user_id=user.id, execution_id=execution_id)


@router.post("/executions/{execution_id}/resume")
async def resume(
    execution_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    return await service.resume_execution(
        db, user=user, execution_id=execution_id, settings=settings
    )


@router.post("/executions/{execution_id}/retry", status_code=201)
async def retry(
    execution_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    return await service.retry_execution(
        db, user=user, execution_id=execution_id, settings=settings
    )


# ---------------------------------------------------------------------------
# Checkpoints
# ---------------------------------------------------------------------------


@router.get("/approvals")
async def list_checkpoints(
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(None, max_length=16),
    limit: int = Query(50, ge=1, le=100),
) -> list[dict[str, Any]]:
    rows = await service.list_checkpoints(db, user_id=user.id, status=status, limit=limit)
    return [
        {
            "id": str(row.id),
            "execution_id": str(row.execution_id),
            "step_id": row.step_id,
            "kind": row.kind,
            "title": row.title,
            "description": row.description,
            "status": row.status,
            "level": row.level,
            "risk": row.risk,
            "proposal_id": str(row.proposal_id) if row.proposal_id else None,
            "args_hash": row.args_hash,
            "expires_at": row.expires_at.isoformat(),
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


@router.post("/approvals/{checkpoint_id}/approve")
async def approve(
    checkpoint_id: uuid.UUID,
    payload: CheckpointDecision,
    db: DbSession,
    session: CurrentSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    reauth_token: Annotated[str | None, Header(alias="X-Reauth-Token")] = None,
) -> dict[str, Any]:
    """Approve a checkpoint; requires re-authentication; single-use hash-bound approval."""
    if not session_service.reauth_valid(session, reauth_token):
        raise Unauthenticated(
            "Re-authentication required to approve this action", code="REAUTH_REQUIRED"
        )
    session.reauth_token_hash = None
    session.reauth_expires_at = None
    result = await service.approve_checkpoint(
        db,
        user=user,
        checkpoint_id=checkpoint_id,
        settings=settings,
        reauth_used=True,
        note=payload.note,
    )
    return result


@router.post("/approvals/{checkpoint_id}/reject")
async def reject(
    checkpoint_id: uuid.UUID,
    payload: CheckpointDecision,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    return await service.reject_checkpoint(
        db, user_id=user.id, checkpoint_id=checkpoint_id, note=payload.note
    )


# ---------------------------------------------------------------------------
# Scheduling
# ---------------------------------------------------------------------------


@router.post("/schedules", status_code=201)
async def create_schedule(
    payload: ScheduleCreate, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    try:
        job = await scheduler.create_scheduled_job(
            db,
            user_id=user.id,
            name=payload.name,
            workflow_id=payload.workflow_id,
            workflow_template=payload.workflow_template,
            schedule_type=payload.schedule_type,
            run_at=payload.run_at,
            interval_seconds=payload.interval_seconds,
            cron=payload.cron,
            event_name=payload.event_name,
            payload=payload.payload,
            max_runs=payload.max_runs,
        )
    except ValueError as exc:
        from app.core.errors import ValidationFailed

        raise ValidationFailed(str(exc)) from exc
    await db.commit()
    return {
        "id": str(job.id),
        "name": job.name,
        "status": job.status,
        "next_run_at": job.next_run_at.isoformat() if job.next_run_at else None,
    }


@router.get("/schedules")
async def list_schedules(
    db: DbSession,
    user: CurrentUser,
    status: str | None = None,
    limit: int = Query(50, ge=1, le=100),
) -> list[dict[str, Any]]:
    rows = await scheduler.list_scheduled_jobs(db, user_id=user.id, status=status, limit=limit)
    return [_schedule_out(row) for row in rows]


def _schedule_out(row) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "schedule_type": row.schedule_type,
        "status": row.status,
        "workflow_id": str(row.workflow_id) if row.workflow_id else None,
        "workflow_template": row.workflow_template,
        "cron": row.cron,
        "interval_seconds": row.interval_seconds,
        "event_name": row.event_name,
        "next_run_at": row.next_run_at.isoformat() if row.next_run_at else None,
        "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
        "last_status": row.last_status,
        "run_count": row.run_count,
        "last_error": row.last_error,
    }


@router.post("/schedules/{job_id}/pause")
async def pause_schedule(
    job_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await scheduler.set_scheduled_job_status(
        db, user_id=user.id, job_id=job_id, status="paused"
    )
    await db.commit()
    return _schedule_out(row)


@router.post("/schedules/{job_id}/resume")
async def resume_schedule(
    job_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await scheduler.set_scheduled_job_status(
        db, user_id=user.id, job_id=job_id, status="active"
    )
    await db.commit()
    return _schedule_out(row)


@router.post("/schedules/{job_id}/cancel")
async def cancel_schedule(
    job_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await scheduler.set_scheduled_job_status(
        db, user_id=user.id, job_id=job_id, status="cancelled"
    )
    await db.commit()
    return _schedule_out(row)


@router.post("/scheduler/tick")
async def scheduler_tick(
    db: DbSession, user: CurrentUser, settings: AppSettings, _csrf: CsrfProtected
) -> dict[str, Any]:
    """Run all due persistent scheduled jobs for this owner's user resolver scope."""
    from app.modules.users.models import User

    async def user_resolver(user_id):
        from app.db.session import get_session_factory

        factory = get_session_factory()
        async with factory() as session:
            found = await session.get(User, user_id)
            if found is not None:
                session.expunge(found)
            return found

    # Owner-only tick; per-job user scoping enforced; no cross-user access.
    result = await scheduler.run_due_jobs(
        db, user_resolver=user_resolver, settings=settings, user_id=user.id
    )
    return result


@router.post("/triggers/events/{event_name}")
async def trigger_event(
    event_name: str,
    payload: EventTrigger,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    return await scheduler.trigger_event(
        db, user=user, event_name=event_name, payload=payload.payload, settings=settings
    )


# ---------------------------------------------------------------------------
# Proactive
# ---------------------------------------------------------------------------


@router.post("/proactive/scan")
async def proactive_scan(
    db: DbSession, user: CurrentUser, settings: AppSettings, _csrf: CsrfProtected
) -> dict[str, Any]:
    result = await proactive_service.scan(db, user=user, settings=settings)
    await db.commit()
    return result


@router.get("/proactive/suggestions")
async def proactive_suggestions(
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(None, max_length=16),
    kind: str | None = Query(None, max_length=48),
    limit: int = Query(50, ge=1, le=100),
) -> list[dict[str, Any]]:
    rows = await proactive_service.list_suggestions(
        db, user_id=user.id, status=status, kind=kind, limit=limit
    )
    return [
        {
            "id": str(row.id),
            "kind": row.kind,
            "title": row.title,
            "description": row.description,
            "priority": row.priority,
            "domain": row.domain,
            "source_ref": row.source_ref,
            "suggested_action": row.suggested_action,
            "status": row.status,
            "created_at": row.created_at.isoformat(),
            "separated_from_executed_actions": True,
        }
        for row in rows
    ]


@router.post("/proactive/suggestions/{suggestion_id}/dismiss")
async def dismiss_suggestion(
    suggestion_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await proactive_service.update_suggestion_status(
        db, user_id=user.id, suggestion_id=suggestion_id, status="dismissed"
    )
    await db.commit()
    return {"id": str(row.id), "status": row.status}


class DeliveryPreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    quiet_start: str | None = Field(default=None, max_length=5)
    quiet_end: str | None = Field(default=None, max_length=5)


async def _delivery_preferences_out(db: DbSession, user, settings: AppSettings) -> dict[str, Any]:
    pref = await proactive_service.get_delivery_preference(db, user_id=user.id)
    link = await telegram_service.get_link_for_user(db, user_id=user.id)
    return {
        **pref,
        "telegram_delivery_config_enabled": bool(
            settings.proactive_telegram_delivery_enabled
        ),
        "telegram_linked": link is not None,
    }


@router.get("/proactive/delivery-preferences")
async def get_delivery_preferences(
    db: DbSession, user: CurrentUser, settings: AppSettings
) -> dict[str, Any]:
    return await _delivery_preferences_out(db, user, settings)


@router.put("/proactive/delivery-preferences")
async def update_delivery_preferences(
    payload: DeliveryPreferenceUpdate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    try:
        await proactive_service.set_delivery_preference(
            db,
            settings,
            user,
            enabled=payload.enabled,
            quiet_start=payload.quiet_start,
            quiet_end=payload.quiet_end,
        )
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from exc
    await audit_life(
        db,
        user.id,
        "proactive.delivery_preferences.updated",
        "proactive_preferences",
        str(user.id),
        meta={
            "enabled": payload.enabled,
            "quiet_start": payload.quiet_start,
            "quiet_end": payload.quiet_end,
        },
    )
    await db.commit()
    return await _delivery_preferences_out(db, user, settings)


# Step 5: spec-shaped aliases at /api/v1/proactive/* (the canonical routes
# above stay at /api/v1/workflows/proactive/* for backward compatibility).
proactive_alias_router = APIRouter(tags=["proactive"])
proactive_alias_router.post("/proactive/scan")(proactive_scan)
proactive_alias_router.get("/proactive/suggestions")(proactive_suggestions)
proactive_alias_router.post("/proactive/suggestions/{suggestion_id}/dismiss")(
    dismiss_suggestion
)
proactive_alias_router.get("/proactive/delivery-preferences")(get_delivery_preferences)
proactive_alias_router.put("/proactive/delivery-preferences")(
    update_delivery_preferences
)


# ---------------------------------------------------------------------------
# Emergency stop / pause / resume
# ---------------------------------------------------------------------------


@router.post("/emergency-stop")
async def emergency_stop(db: DbSession, user: CurrentUser, _csrf: CsrfProtected) -> dict[str, Any]:
    return await service.emergency_stop(db, user_id=user.id)


@router.post("/pause-all")
async def pause_all(db: DbSession, user: CurrentUser, _csrf: CsrfProtected) -> dict[str, Any]:
    """Autonomy pause (emergency stop); separate explicit resume required."""
    return await service.emergency_stop(db, user_id=user.id)
