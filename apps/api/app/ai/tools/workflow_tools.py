# mypy: ignore-errors
"""Phase 5 workflow + scheduling + proactive orchestrator tools."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.base import ToolContext
from app.core.authz import Level


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _WorkflowRun(_Base):
    workflow_id: uuid.UUID | None = None
    template: str | None = Field(None, max_length=120)
    input: dict[str, Any] = Field(default_factory=dict)


async def workflow_list(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.workflows.service import list_definitions

    rows = await list_definitions(ctx.db, user_id=ctx.user.id)
    return {
        "items": [
            {"id": str(row.id), "name": row.name, "status": row.status, "version": row.version}
            for row in rows
        ]
    }


async def workflow_run(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    """Create a workflow execution. Mutating steps inside still need approvals."""
    from app.modules.workflows.service import run_definition, run_template

    args = _WorkflowRun.model_validate(raw.model_dump())
    if args.template:
        return await run_template(
            ctx.db, user=ctx.user, name=args.template, input=args.input, settings=ctx.app_settings
        )
    if args.workflow_id is None:
        return {"error": "workflow_id or template is required"}
    return await run_definition(
        ctx.db,
        user=ctx.user,
        workflow_id=args.workflow_id,
        input=args.input,
        settings=ctx.app_settings,
    )


class _WorkflowControl(_Base):
    execution_id: uuid.UUID


async def workflow_status(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.workflows.service import get_execution_detail

    args = _WorkflowControl.model_validate(raw.model_dump())
    return await get_execution_detail(ctx.db, user_id=ctx.user.id, execution_id=args.execution_id)


async def workflow_cancel(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.workflows.service import cancel_execution

    args = _WorkflowControl.model_validate(raw.model_dump())
    return await cancel_execution(ctx.db, user_id=ctx.user.id, execution_id=args.execution_id)


class _Schedule(_Base):
    name: str = Field(..., max_length=300)
    workflow_id: uuid.UUID | None = None
    template: str | None = Field(None, max_length=120)
    schedule_type: str = Field("interval", max_length=24)
    interval_seconds: int | None = Field(None, ge=30)
    cron: str | None = Field(None, max_length=120)
    run_at: str | None = None
    event_name: str | None = Field(None, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)


async def schedule_create(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.workflows.scheduler import create_scheduled_job

    args = _Schedule.model_validate(raw.model_dump())
    job = await create_scheduled_job(
        ctx.db,
        user_id=ctx.user.id,
        name=args.name,
        workflow_id=args.workflow_id,
        workflow_template=args.template,
        schedule_type=args.schedule_type,
        interval_seconds=args.interval_seconds,
        cron=args.cron,
        run_at=args.run_at,
        event_name=args.event_name,
        payload=args.payload,
    )
    return {
        "id": str(job.id),
        "name": job.name,
        "next_run_at": job.next_run_at.isoformat() if job.next_run_at else None,
    }


async def proactive_scan(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    """Run proactive scans. Suggestions only; nothing high-impact executes."""
    from app.modules.proactive.service import scan

    return await scan(ctx.db, user=ctx.user, settings=ctx.app_settings)


WORKFLOW_TOOLS: list[tuple[str, str, str, Level, type[BaseModel], Any, bool]] = [
    (
        "workflow.list",
        "workflows",
        "List workflow definitions.",
        Level.OBSERVE,
        _Base,
        workflow_list,
        False,
    ),
    (
        "workflow.status",
        "workflows",
        "Get workflow execution detail + history.",
        Level.OBSERVE,
        _WorkflowControl,
        workflow_status,
        False,
    ),
    (
        "workflow.run",
        "workflows",
        "Start a workflow execution; mutating steps still require individual approvals.",
        Level.EXECUTE_APPROVED,
        _WorkflowRun,
        workflow_run,
        True,
    ),
    (
        "workflow.cancel",
        "workflows",
        "Cancel a running workflow.",
        Level.EXECUTE_APPROVED,
        _WorkflowControl,
        workflow_cancel,
        True,
    ),
    (
        "schedule.create",
        "workflows",
        "Create a scheduled recurring/one-off/event job (persistent; approval required).",
        Level.EXECUTE_APPROVED,
        _Schedule,
        schedule_create,
        True,
    ),
    (
        "proactive.scan",
        "workflows",
        "Scan for suggestions; suggestions are separated from executed actions.",
        Level.OBSERVE,
        _Base,
        proactive_scan,
        False,
    ),
]
