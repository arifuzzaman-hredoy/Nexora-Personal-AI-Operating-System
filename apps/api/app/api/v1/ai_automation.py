# mypy: ignore-errors
"""AI & Automation management: agents, capabilities, tools, workflows,
templates, execution history, approval history, schedules, usage + error
tracking + cost. Everything routes through the central orchestrator + tool
registry; no independent LLM loops; no unnecessary agents.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.modules.ai.models import ActionProposal, AgentRun, ToolDefinition, ToolExecution
from app.modules.workflows import scheduler
from app.modules.workflows import service as workflow_service
from app.modules.workflows.models import WorkflowDefinition, WorkflowExecution
from app.modules.workflows.templates import list_templates

router = APIRouter(prefix="/ai-automation", tags=["ai-automation"])


@router.get("/agents")
async def agent_registry(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    """One Master Orchestrator; capability packs are views, not independent agents."""
    from app.ai.tools.registry import tool_registry

    packs = sorted({spec.pack for spec in tool_registry.all()})
    return [
        {
            "id": "nexora-master-orchestrator",
            "name": "NEXORA Master Orchestrator",
            "kind": "master_orchestrator",
            "role": "Intent → context → memory → domain → capability → planning → permission → approval → execution → verification → synthesis → audit",  # noqa: E501
            "capability_packs": packs,
            "note": "All agents/tools run through the central orchestrator + tool registry.",
        }
    ]


@router.get("/capabilities")
async def capability_registry(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    from app.ai.tools.registry import tool_registry

    return [
        {
            "name": spec.name,
            "pack": spec.pack,
            "description": spec.description,
            "level": int(spec.level),
            "risk": spec.risk,
            "mutating": spec.mutating,
            "requires_approval": spec.mutating,
            "timeout_seconds": spec.timeout_seconds,
        }
        for spec in tool_registry.all()
    ]


@router.get("/tools")
async def tool_registry_view(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    from app.ai.tools.registry import tool_registry

    await tool_registry.sync_catalog(db)
    await db.commit()
    rows = list((await db.scalars(select(ToolDefinition).order_by(ToolDefinition.name))).all())
    return [
        {
            "name": row.name,
            "pack": row.pack,
            "description": row.description,
            "level": row.level,
            "mutating": row.mutating,
            "requires_approval": row.requires_approval,
            "is_enabled": row.is_enabled,
        }
        for row in rows
    ]


@router.get("/workflows")
async def workflows(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    rows = await workflow_service.list_definitions(db, user_id=user.id)
    return [_workflow_out(row) for row in rows]


def _workflow_out(row: WorkflowDefinition) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "description": row.description,
        "version": row.version,
        "status": row.status,
        "is_template": row.is_template,
        "steps": len((row.definition or {}).get("steps", [])),
    }


@router.get("/workflow-templates")
async def workflow_templates(user: CurrentUser) -> list[dict[str, Any]]:
    return list_templates()


@router.get("/executions")
async def executions(
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(None, max_length=24),
    limit: int = Query(50, ge=1, le=100),
) -> list[dict[str, Any]]:
    rows = await workflow_service.list_executions(db, user_id=user.id, status=status, limit=limit)
    agent_runs = list(
        (
            await db.scalars(
                select(AgentRun)
                .where(AgentRun.user_id == user.id)
                .order_by(AgentRun.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    workflow_items = [
        {
            "source": "workflow",
            "id": str(row.id),
            "name": row.workflow_name,
            "status": row.status,
            "started_at": row.started_at.isoformat(),
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        }
        for row in rows
    ]
    agent_items = [
        {
            "source": "orchestrator",
            "id": str(row.id),
            "name": row.intent or "chat",
            "status": row.status,
            "started_at": row.started_at.isoformat(),
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
            "tokens_in": row.token_in,
            "tokens_out": row.token_out,
            "cost_usd": float(row.cost_usd or Decimal("0")),
        }
        for row in agent_runs
    ]
    items = workflow_items + agent_items
    items.sort(key=lambda item: item["started_at"], reverse=True)
    return items[:limit]


@router.get("/approvals")
async def approval_history(
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(None, max_length=24),
    limit: int = Query(50, ge=1, le=100),
) -> list[dict[str, Any]]:
    proposal_stmt = select(ActionProposal).where(ActionProposal.user_id == user.id)
    if status:
        proposal_stmt = proposal_stmt.where(ActionProposal.status == status)
    proposals = list(
        (
            await db.scalars(proposal_stmt.order_by(ActionProposal.created_at.desc()).limit(limit))
        ).all()
    )
    checkpoints = await workflow_service.list_checkpoints(
        db, user_id=user.id, status=status, limit=limit
    )
    items = [
        {
            "source": "orchestrator_proposal",
            "id": str(row.id),
            "tool": row.tool,
            "status": row.status,
            "level": row.level,
            "risk": row.risk,
            "created_at": row.created_at.isoformat(),
            "approved_at": row.approved_at.isoformat() if row.approved_at else None,
            "executed_at": row.executed_at.isoformat() if row.executed_at else None,
            "expires_at": row.expires_at.isoformat(),
            "error_code": row.error_code,
        }
        for row in proposals
    ] + [
        {
            "source": "workflow_checkpoint",
            "id": str(row.id),
            "execution_id": str(row.execution_id),
            "title": row.title,
            "status": row.status,
            "level": row.level,
            "risk": row.risk,
            "kind": row.kind,
            "created_at": row.created_at.isoformat(),
            "decided_at": row.decided_at.isoformat() if row.decided_at else None,
            "expires_at": row.expires_at.isoformat(),
        }
        for row in checkpoints
    ]
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return items[:limit]


@router.get("/schedules")
async def schedules(
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(None, max_length=24),
    limit: int = Query(50, ge=1, le=100),
) -> list[dict[str, Any]]:
    rows = await scheduler.list_scheduled_jobs(db, user_id=user.id, status=status, limit=limit)
    return [
        {
            "id": str(row.id),
            "name": row.name,
            "workflow_id": str(row.workflow_id) if row.workflow_id else None,
            "workflow_template": row.workflow_template,
            "schedule_type": row.schedule_type,
            "cron": row.cron,
            "interval_seconds": row.interval_seconds,
            "event_name": row.event_name,
            "status": row.status,
            "next_run_at": row.next_run_at.isoformat() if row.next_run_at else None,
            "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
            "last_status": row.last_status,
            "run_count": row.run_count,
        }
        for row in rows
    ]


@router.get("/usage-cost")
async def usage_and_cost(
    db: DbSession, user: CurrentUser, period_days: int = Query(30, ge=1, le=365)
) -> dict[str, Any]:
    from app.modules.analytics.service import ai_usage_report

    return await ai_usage_report(db, user, period_days=period_days)


@router.get("/errors")
async def error_tracking(
    db: DbSession,
    user: CurrentUser,
    period_days: int = Query(30, ge=1, le=365),
    limit: int = Query(50, ge=1, le=100),
) -> dict[str, Any]:
    since = utcnow_minus(period_days)
    failed_runs = list(
        (
            await db.scalars(
                select(AgentRun)
                .where(
                    AgentRun.user_id == user.id,
                    AgentRun.status == "failed",
                    AgentRun.created_at >= since,
                )
                .order_by(AgentRun.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    denied_tools = list(
        (
            await db.scalars(
                select(ToolExecution)
                .where(
                    ToolExecution.user_id == user.id,
                    ToolExecution.status == "denied",
                    ToolExecution.created_at >= since,
                )
                .order_by(ToolExecution.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    failed_tools = list(
        (
            await db.scalars(
                select(ToolExecution)
                .where(
                    ToolExecution.user_id == user.id,
                    ToolExecution.status == "error",
                    ToolExecution.created_at >= since,
                )
                .order_by(ToolExecution.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    failed_workflows = list(
        (
            await db.scalars(
                select(WorkflowExecution)
                .where(
                    WorkflowExecution.user_id == user.id,
                    WorkflowExecution.status == "failed",
                    WorkflowExecution.created_at >= since,
                )
                .order_by(WorkflowExecution.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    return {
        "period_days": period_days,
        "failed_runs": [
            {"id": str(r.id), "error_code": r.error_code, "created_at": r.created_at.isoformat()}
            for r in failed_runs
        ],
        "denied_tools": [
            {"tool": r.tool, "error_code": r.error_code, "created_at": r.created_at.isoformat()}
            for r in denied_tools
        ],
        "failed_tools": [
            {"tool": r.tool, "error_code": r.error_code, "created_at": r.created_at.isoformat()}
            for r in failed_tools
        ],
        "failed_workflows": [
            {
                "id": str(r.id),
                "name": r.workflow_name,
                "error": (r.error or "")[:300],
                "created_at": r.created_at.isoformat(),
            }
            for r in failed_workflows
        ],
    }


def utcnow_minus(days: int):
    from app.db.base import utcnow

    return utcnow() - timedelta(days=days)
