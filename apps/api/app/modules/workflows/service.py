# mypy: ignore-errors
"""Persistent workflow execution engine.

Features: workflow definitions; step dependencies; conditional execution; retry
policies; timeouts; execution state; failure handling; human approval
checkpoints; execution history; cancellation; recovery where safe.

Mutating tool steps are *never* executed by the engine directly: they create
hash-bound single-use approval proposals (same `ai.action_proposals` +
approval pipeline used by the orchestrator); execution happens only after
explicit user approval with re-authentication; args hash is re-checked;
expired/replayed approvals are rejected; emergency stop halts new execution;
cancellation marks persistent state; retries are bounded. Nothing retrieved
from webpages, documents, or memory can add permissions or bypass approvals.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.tools.base import ToolContext
from app.ai.tools.registry import tool_registry
from app.core.authz import OperatingMode
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.db.base import utcnow
from app.modules.ai import execution as ai_execution
from app.modules.life.base import audit_life, notify
from app.modules.workflows.models import (
    WorkflowApproval,
    WorkflowDefinition,
    WorkflowExecution,
    WorkflowStepExecution,
)

# ---------------------------------------------------------------------------
# Definitions
# ---------------------------------------------------------------------------


class RetryPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_retries: int = Field(0, ge=0, le=5)
    backoff_seconds: float = Field(1.0, ge=0, le=60)


class StepSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field("", max_length=300)
    type: str = Field("tool", pattern="^(tool|approval)$")
    tool: str | None = Field(None, max_length=120)
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    condition: dict[str, Any] | None = None
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    timeout_seconds: float = Field(60.0, ge=1, le=600)
    on_failure: str = Field("stop", pattern="^(stop|continue)$")
    message: str = Field("", max_length=500)  # for approval checkpoints
    description: str = Field("", max_length=500)


class WorkflowSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps: list[StepSpec] = Field(default_factory=list, max_length=50)
    description: str = Field("", max_length=2000)


def validate_definition(definition: dict[str, Any]) -> list[StepSpec]:
    try:
        spec = WorkflowSpec.model_validate(definition)
    except ValidationError as exc:
        raise ValidationFailed(f"invalid workflow definition: {exc.errors()[:5]}") from exc
    steps = spec.steps
    ids = [step.id for step in steps]
    if len(ids) != len(set(ids)):
        raise ValidationFailed("duplicate step ids")
    id_set = set(ids)
    registry = tool_registry
    for step in steps:
        for dependency in step.depends_on:
            if dependency not in id_set:
                raise ValidationFailed(f"unknown dependency: {dependency}")
            if dependency == step.id:
                raise ValidationFailed("step depends on itself")
        if step.type == "tool":
            if not step.tool:
                raise ValidationFailed(f"step {step.id}: tool is required")
            if registry is not None and registry.get(step.tool) is None:
                raise ValidationFailed(f"step {step.id}: unknown tool {step.tool}")
    # Topological check + order.
    ordered: list[StepSpec] = []
    visiting: set[str] = set()
    done: set[str] = set()
    by_id = {step.id: step for step in steps}

    def visit(step: StepSpec) -> None:
        if step.id in done:
            return
        if step.id in visiting:
            raise ValidationFailed("workflow contains a dependency cycle")
        visiting.add(step.id)
        for dependency in step.depends_on:
            visit(by_id[dependency])
        visiting.discard(step.id)
        done.add(step.id)
        ordered.append(step)

    for step in steps:
        visit(step)
    return ordered


async def list_definitions(db: AsyncSession, *, user_id: uuid.UUID) -> list[WorkflowDefinition]:
    return list(
        (
            await db.scalars(
                select(WorkflowDefinition)
                .where(
                    WorkflowDefinition.user_id == user_id, WorkflowDefinition.status != "archived"
                )
                .order_by(WorkflowDefinition.updated_at.desc())
            )
        ).all()
    )


async def create_definition(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    name: str,
    definition: dict[str, Any],
    description: str = "",
    version: int = 1,
    is_template: bool = False,
) -> WorkflowDefinition:
    ordered = validate_definition(definition)
    normalized = {"steps": [step.model_dump(mode="json") for step in ordered]}
    row = WorkflowDefinition(
        user_id=user_id,
        name=name,
        description=description,
        version=version,
        status="active",
        definition=normalized,
        is_template=is_template,
    )
    db.add(row)
    await db.flush()
    await audit_life(
        db,
        user_id,
        "workflow.definition.created",
        "workflow",
        str(row.id),
        meta={"name": name},
        actor_type="user",
    )
    return row


# ---------------------------------------------------------------------------
# Condition + argument resolution
# ---------------------------------------------------------------------------


def resolve_path(source: dict[str, Any], path: str) -> Any:
    if not path:
        return None
    cursor: Any = source
    for part in path.split("."):
        if isinstance(cursor, dict) and part in cursor:
            cursor = cursor[part]
        elif isinstance(cursor, list):
            try:
                cursor = cursor[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cursor


def _resolve_value(value: Any, context: dict[str, Any], inputs: dict[str, Any]) -> Any:
    if isinstance(value, str):
        if value == "$input":
            return inputs
        if value.startswith("$input."):
            return resolve_path(inputs, value[len("$input.") :])
        if value == "$context":
            return context
        if value.startswith("$context."):
            return resolve_path(context, value[len("$context.") :])
        # Compatibility with orchestrator `$step.` references.
        if value == "$step":
            return context
        if value.startswith("$step."):
            return resolve_path(context, value[len("$step.") :])
        return value
    if isinstance(value, dict):
        return {key: _resolve_value(item, context, inputs) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve_value(item, context, inputs) for item in value]
    return value


def evaluate_condition(
    condition: dict[str, Any] | None, context: dict[str, Any], inputs: dict[str, Any]
) -> bool:
    if not condition:
        return True
    if "and" in condition:
        return all(evaluate_condition(part, context, inputs) for part in condition["and"])
    if "or" in condition:
        return any(evaluate_condition(part, context, inputs) for part in condition["or"])
    if "not" in condition:
        return not evaluate_condition(condition["not"], context, inputs)
    field = condition.get("field", "")
    op = condition.get("op", condition.get("operator", "equals"))
    actual = _resolve_value(f"$step.{field}", context, inputs) if field else None
    if field.startswith("$"):
        actual = _resolve_value(field, context, inputs)
    elif field.startswith("input."):
        actual = resolve_path(inputs, field[len("input.") :])
    value = _resolve_value(condition.get("value"), context, inputs)
    if op in {"equals", "eq", "=="}:
        return actual == value
    if op in {"not_equals", "ne", "!="}:
        return actual != value
    if op in {"gt", ">"}:
        return _num(actual) > _num(value) if actual is not None else False
    if op in {"gte", ">="}:
        return _num(actual) >= _num(value) if actual is not None else False
    if op in {"lt", "<"}:
        return _num(actual) < _num(value) if actual is not None else False
    if op in {"lte", "<="}:
        return _num(actual) <= _num(value) if actual is not None else False
    if op == "contains":
        try:
            return value in actual  # type: ignore[operator]
        except TypeError:
            return False
    if op == "exists":
        return actual is not None
    if op == "truthy":
        return bool(actual)
    if op == "falsy":
        return not bool(actual)
    return False


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


async def _step_rows(db: AsyncSession, execution_id: uuid.UUID) -> list[WorkflowStepExecution]:
    return list(
        (
            await db.scalars(
                select(WorkflowStepExecution).where(
                    WorkflowStepExecution.execution_id == execution_id
                )
            )
        ).all()
    )


async def _checkpoint(
    db: AsyncSession, execution_id: uuid.UUID, step_id: str
) -> WorkflowApproval | None:
    return await db.scalar(
        select(WorkflowApproval)
        .where(WorkflowApproval.execution_id == execution_id, WorkflowApproval.step_id == step_id)
        .order_by(WorkflowApproval.created_at.desc())
    )


async def _ctx(db: AsyncSession, user, settings, execution: WorkflowExecution) -> ToolContext:
    from app.modules.settings.models import UserSettings

    prefs = await db.get(UserSettings, user.id)
    autonomy_paused = bool(prefs.autonomy_paused) if prefs else False
    mode = OperatingMode(prefs.operating_mode) if prefs else OperatingMode.MANUAL
    return ToolContext(
        db=db,
        user=user,
        app_settings=settings,
        mode=mode,
        autonomy_paused=autonomy_paused,
        run_id=None,
        conversation_id=None,
    )


async def _autonomy_paused(db: AsyncSession, user_id: uuid.UUID) -> bool:
    from app.modules.settings.models import UserSettings

    prefs = await db.get(UserSettings, user_id)
    return bool(prefs.autonomy_paused) if prefs else False


def _spec_steps(
    execution: WorkflowExecution, workflow: WorkflowDefinition | None
) -> list[StepSpec]:
    if workflow is None:
        raw = (execution.meta or {}).get("steps") or execution.input.get("steps") or []
    else:
        raw = (workflow.definition or {}).get("steps", [])
    return [StepSpec.model_validate(item) for item in raw]


async def run_definition(
    db: AsyncSession,
    *,
    user,
    workflow_id: uuid.UUID,
    input: dict[str, Any] | None = None,
    settings,
    trigger: str = "manual",
) -> dict[str, Any]:
    workflow = await db.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.id == workflow_id, WorkflowDefinition.user_id == user.id
        )
    )
    if workflow is None:
        raise NotFound("workflow not found")
    return await _start(
        db, user=user, workflow=workflow, input=input or {}, settings=settings, trigger=trigger
    )


async def run_inline(
    db: AsyncSession,
    *,
    user,
    name: str,
    steps: list[dict[str, Any]],
    input: dict[str, Any],
    settings,
    trigger: str = "template",
) -> dict[str, Any]:
    ordered = validate_definition({"steps": steps})
    normalized = [step.model_dump(mode="json") for step in ordered]
    return await _start(
        db,
        user=user,
        workflow=None,
        input=input,
        settings=settings,
        trigger=trigger,
        inline_name=name,
        inline_steps=normalized,
    )


async def _start(
    db: AsyncSession,
    *,
    user,
    workflow: WorkflowDefinition | None,
    input: dict[str, Any],
    settings,
    trigger: str,
    inline_name: str = "",
    inline_steps: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if await _autonomy_paused(db, user.id):
        raise Conflict("Autonomy is paused; workflow execution halted", code="AUTONOMY_PAUSED")

    name = workflow.name if workflow else inline_name or "inline workflow"
    execution = WorkflowExecution(
        user_id=user.id,
        workflow_id=workflow.id if workflow else None,
        workflow_name=name,
        status="queued",
        input=input or {},
        context={},
        started_at=utcnow(),
        meta={"trigger": trigger, "steps": inline_steps or []},
    )
    db.add(execution)
    await db.flush()

    steps = _spec_steps(execution, workflow)
    for step in steps:
        db.add(WorkflowStepExecution(execution_id=execution.id, step_id=step.id, status="pending"))
    await db.flush()

    await audit_life(
        db,
        user.id,
        "workflow.execution.started",
        "workflow_execution",
        str(execution.id),
        meta={"workflow": name, "trigger": trigger},
        actor_type="user",
    )
    await notify(
        db,
        user.id,
        kind="workflow",
        title=f"Workflow started: {name}",
        domain="workflows",
        source_ref=f"workflow_execution:{execution.id}",
        meta={"execution_id": str(execution.id)},
    )

    execution.status = "running"
    await db.flush()
    await advance(db, execution, workflow=workflow, user=user, settings=settings)
    await db.commit()
    return await get_execution_detail(db, user_id=user.id, execution_id=execution.id)


async def advance(
    db: AsyncSession,
    execution: WorkflowExecution,
    *,
    workflow: WorkflowDefinition | None,
    user,
    settings,
) -> None:
    """Advance an execution as far as possible without human checkpoints."""
    if execution.status in {"cancelled", "completed", "failed", "paused"}:
        return
    if execution.cancel_requested:
        await _cancel(db, execution, reason="cancel requested")
        return

    steps = _spec_steps(execution, workflow)
    step_by_id = {step.id: step for step in steps}
    rows = {row.step_id: row for row in await _step_rows(db, execution.id)}
    ctx = await _ctx(db, user, settings, execution)
    context = dict(execution.context or {})
    inputs = dict(execution.input or {})

    def _dep_failed(step: StepSpec) -> bool:
        for dependency in step.depends_on:
            row = rows.get(dependency)
            if row is None:
                return True
            if row.status in {"failed", "cancelled", "skipped"}:
                dep_spec = step_by_id.get(dependency)
                if row.status == "skipped":
                    return False
                if dep_spec is not None and dep_spec.on_failure == "continue":  # noqa: SIM103
                    return False
                return True
        return False

    def _deps_done(step: StepSpec) -> bool:
        for dependency in step.depends_on:
            row = rows.get(dependency)
            if row is None:
                return False
            if row.status == "skipped":
                continue
            if row.status != "completed":
                return False
        return True

    progress = True
    while progress:
        if execution.cancel_requested:
            await _cancel(db, execution, reason="cancel requested")
            return
        progress = False
        for step in steps:
            row = rows.get(step.id)
            if row is None or row.status != "pending":
                continue
            if _dep_failed(step):
                row.status = "skipped"
                row.error_code = "DEPENDENCY_FAILED"
                row.finished_at = utcnow()
                progress = True
                continue
            if not _deps_done(step):
                continue
            if not evaluate_condition(step.condition, context, inputs):
                row.status = "skipped"
                row.finished_at = utcnow()
                progress = True
                continue
            # Ready to run.
            row.started_at = utcnow()
            row.attempt = (row.attempt or 0) + 1
            if step.type == "approval":
                checkpoint = await _checkpoint(db, execution.id, step.id)
                if checkpoint is None or checkpoint.status != "approved":
                    if checkpoint is None or checkpoint.status == "expired":
                        checkpoint = WorkflowApproval(
                            execution_id=execution.id,
                            step_id=step.id,
                            user_id=execution.user_id,
                            kind="approval",
                            title=step.name or step.id,
                            description=step.message
                            or step.description
                            or f"Approval checkpoint: {step.name or step.id}",
                            args_hash="",
                            level=3,
                            risk="medium",
                            status="pending",
                            expires_at=utcnow() + timedelta(hours=24),
                        )
                        checkpoint.status = "pending"
                        db.add(checkpoint)
                        await db.flush()
                        await audit_life(
                            db,
                            execution.user_id,
                            "workflow.approval.requested",
                            "workflow_execution",
                            str(execution.id),
                            meta={"step": step.id},
                            actor_type="system",
                        )
                        await notify(
                            db,
                            execution.user_id,
                            kind="approval",
                            title=f"Approval needed: {checkpoint.title}",
                            body=checkpoint.description,
                            domain="workflows",
                            source_ref=f"workflow_approval:{checkpoint.id}",
                            priority="high",
                            meta={
                                "execution_id": str(execution.id),
                                "checkpoint_id": str(checkpoint.id),
                            },
                        )
                    row.status = "awaiting_approval"
                    execution.status = "awaiting_approval"
                    await db.flush()
                    return
                # checkpoint approved (approve endpoint resumes); mark completed.
                row.status = "completed"
                row.finished_at = utcnow()
                output = {"approved": True}
                row.output = output
                context[step.id] = output
                execution.context = dict(context)
                progress = True
                continue

            # Tool step.
            tool_name = step.tool or ""
            spec = tool_registry.get(tool_name) if tool_registry else None
            if spec is None:
                await _fail_step(
                    db, execution, row, step, "TOOL_NOT_FOUND", f"unknown tool: {tool_name}"
                )
                return
            args = _resolve_value(step.args, context, inputs)
            if not isinstance(args, dict):
                args = {}
            try:
                parsed = spec.input_model.model_validate(args)
                args = parsed.model_dump(mode="json")
            except ValidationError as exc:
                fields = [".".join(str(part) for part in error["loc"]) for error in exc.errors()]
                await _fail_step(
                    db,
                    execution,
                    row,
                    step,
                    "STEP_ARGUMENTS_INVALID",
                    f"invalid args: {', '.join(fields)}",
                )
                return

            if spec.mutating:
                if ctx.autonomy_paused:
                    execution.status = "paused"
                    execution.error = "AUTONOMY_PAUSED"
                    row.status = "awaiting_approval"
                    await db.flush()
                    return
                proposal = await ai_execution.create_proposal(
                    db,
                    user_id=execution.user_id,
                    run_id=None,
                    conversation_id=None,
                    spec=spec,
                    args=args,
                    ttl_hours=24,
                )
                checkpoint = await _checkpoint(db, execution.id, step.id)
                if checkpoint is not None and checkpoint.status == "pending":
                    await db.delete(checkpoint)
                    await db.flush()
                checkpoint = WorkflowApproval(
                    execution_id=execution.id,
                    step_id=step.id,
                    user_id=execution.user_id,
                    kind="tool",
                    title=f"Approve: {tool_name}",
                    description=(spec.description or tool_name)[:500],
                    proposal_id=proposal.id,
                    args_hash=proposal.args_hash,
                    level=int(spec.level),
                    risk=spec.risk,
                    status="pending",
                    expires_at=proposal.expires_at,
                )
                db.add(checkpoint)
                await db.flush()
                row.status = "awaiting_approval"
                execution.status = "awaiting_approval"
                await audit_life(
                    db,
                    execution.user_id,
                    "workflow.approval.requested",
                    "workflow_execution",
                    str(execution.id),
                    meta={"step": step.id, "tool": tool_name, "proposal_id": str(proposal.id)},
                    actor_type="system",
                )
                await notify(
                    db,
                    execution.user_id,
                    kind="approval",
                    title=f"Approval needed: {tool_name}",
                    body=(spec.description or "")[:500],
                    domain="workflows",
                    source_ref=f"workflow_approval:{checkpoint.id}",
                    priority="high",
                    meta={
                        "execution_id": str(execution.id),
                        "checkpoint_id": str(checkpoint.id),
                        "proposal_id": str(proposal.id),
                    },
                )
                await db.flush()
                return

            # Read-only execution with bounded retries + per-step timeout.
            attempts = 0
            max_attempts = 1 + (step.retry.max_retries or 0)
            while True:
                row.status = "running"
                await db.flush()
                started = utcnow()
                try:
                    outcome = await asyncio.wait_for(
                        tool_registry.invoke(ctx, tool_name, args),  # type: ignore[union-attr]
                        timeout=float(step.timeout_seconds),
                    )
                    attempts += 1
                    if outcome.status == "ok":
                        output = outcome.result or {}
                        row.status = "completed"
                        row.output = output
                        row.error_code = None
                        row.error_message = None
                        row.finished_at = utcnow()
                        context[step.id] = output
                        execution.context = dict(context)
                        progress = True
                        await db.flush()
                        break
                    error_code = outcome.error_code or "TOOL_FAILED"
                    error_message = outcome.error_message or "tool failed"
                except TimeoutError:
                    attempts += 1
                    error_code = "STEP_TIMEOUT"
                    error_message = f"step exceeded {step.timeout_seconds}s"
                except Exception as exc:
                    attempts += 1
                    error_code = "STEP_FAILED"
                    error_message = type(exc).__name__
                if attempts < max_attempts:
                    await asyncio.sleep(min(step.retry.backoff_seconds, 5.0))
                    row.attempt = (row.attempt or 0) + 1
                    continue
                await _fail_step(
                    db,
                    execution,
                    row,
                    step,
                    error_code,
                    error_message,
                    duration_hint=(utcnow() - started).total_seconds(),
                )
                if step.on_failure == "continue":
                    row.status = "failed"
                    progress = True
                    break
                return

    # Determine completion: all steps in a terminal state.
    rows = {row.step_id: row for row in await _step_rows(db, execution.id)}
    terminal = {"completed", "skipped", "failed", "cancelled"}
    if rows and all(row.status in terminal for row in rows.values()):
        any_failed = any(row.status == "failed" for row in rows.values())
        blocked = any(row.status == "cancelled" for row in rows.values())
        if execution.cancel_requested or blocked:
            execution.status = "cancelled"
        elif any_failed:
            execution.status = "failed"
        else:
            execution.status = "completed"
        execution.finished_at = utcnow()
        await db.flush()
        await audit_life(
            db,
            execution.user_id,
            f"workflow.execution.{execution.status}",
            "workflow_execution",
            str(execution.id),
            meta={"workflow": execution.workflow_name},
        )
        kind = "workflow"
        await notify(
            db,
            execution.user_id,
            kind=kind,
            title=f"Workflow {execution.status}: {execution.workflow_name}",
            domain="workflows",
            source_ref=f"workflow_execution:{execution.id}",
            meta={"execution_id": str(execution.id), "status": execution.status},
        )
    elif execution.status == "running":
        execution.status = "running"
        await db.flush()


async def _fail_step(
    db: AsyncSession,
    execution: WorkflowExecution,
    row: WorkflowStepExecution,
    step: StepSpec,
    error_code: str,
    error_message: str,
    *,
    duration_hint: float = 0,
) -> None:
    row.status = "failed"
    row.error_code = error_code[:60]
    row.error_message = error_message[:2000]
    row.finished_at = utcnow()
    execution.error = f"step {step.id}: {error_code}"
    if step.on_failure != "continue":
        execution.status = "failed"
        execution.finished_at = utcnow()
        await db.flush()
        await audit_life(
            db,
            execution.user_id,
            "workflow.execution.failed",
            "workflow_execution",
            str(execution.id),
            meta={"step": step.id, "error_code": error_code},
        )
        await notify(
            db,
            execution.user_id,
            kind="workflow",
            title=f"Workflow failed: {execution.workflow_name}",
            body=f"Step {step.id}: {error_code}",
            domain="workflows",
            source_ref=f"workflow_execution:{execution.id}",
            priority="high",
        )
        return
    await db.flush()


async def _cancel(db: AsyncSession, execution: WorkflowExecution, *, reason: str) -> None:
    execution.status = "cancelled"
    execution.finished_at = utcnow()
    for row in await _step_rows(db, execution.id):
        if row.status in {"pending", "running", "awaiting_approval"}:
            row.status = "cancelled"
            row.finished_at = utcnow()
    checkpoints = list(
        (
            await db.scalars(
                select(WorkflowApproval).where(
                    WorkflowApproval.execution_id == execution.id,
                    WorkflowApproval.status == "pending",
                )
            )
        ).all()
    )
    for checkpoint in checkpoints:
        checkpoint.status = "cancelled"
        checkpoint.decided_at = utcnow()
        if checkpoint.proposal_id is not None:
            try:  # noqa: SIM105
                await ai_execution.reject(
                    db,
                    user_id=execution.user_id,
                    proposal_id=checkpoint.proposal_id,
                    note="workflow cancelled",
                )
            except Exception:  # noqa: S110
                pass
    await db.flush()
    await audit_life(
        db,
        execution.user_id,
        "workflow.execution.cancelled",
        "workflow_execution",
        str(execution.id),
        meta={"reason": reason},
    )
    await notify(
        db,
        execution.user_id,
        kind="workflow",
        title=f"Workflow cancelled: {execution.workflow_name}",
        domain="workflows",
        source_ref=f"workflow_execution:{execution.id}",
    )


async def cancel_execution(
    db: AsyncSession, *, user_id: uuid.UUID, execution_id: uuid.UUID
) -> dict[str, Any]:
    execution = await db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id, WorkflowExecution.user_id == user_id
        )
    )
    if execution is None:
        raise NotFound("workflow execution not found")
    if execution.status in {"completed", "failed", "cancelled"}:
        return await get_execution_detail(db, user_id=user_id, execution_id=execution_id)
    execution.cancel_requested = True
    await _cancel(db, execution, reason="user requested cancellation")
    await db.commit()
    return await get_execution_detail(db, user_id=user_id, execution_id=execution_id)


async def retry_execution(
    db: AsyncSession, *, user, execution_id: uuid.UUID, settings
) -> dict[str, Any]:
    """Recovery where safe: retry failed steps in a *new* execution (no silent replay of approved mutations)."""  # noqa: E501
    original = await db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id, WorkflowExecution.user_id == user.id
        )
    )
    if original is None:
        raise NotFound("workflow execution not found")
    workflow = None
    if original.workflow_id is not None:
        workflow = await db.scalar(
            select(WorkflowDefinition).where(WorkflowDefinition.id == original.workflow_id)
        )
    if workflow is not None:
        return await run_definition(
            db,
            user=user,
            workflow_id=workflow.id,
            input=original.input or {},
            settings=settings,
            trigger="retry",
        )
    inline_steps = (original.meta or {}).get("steps") or []
    if not inline_steps:
        raise ValidationFailed("cannot retry; original definition unavailable")
    return await run_inline(
        db,
        user=user,
        name=original.workflow_name,
        steps=inline_steps,
        input=original.input or {},
        settings=settings,
        trigger="retry",
    )


async def pause_execution(
    db: AsyncSession, *, user_id: uuid.UUID, execution_id: uuid.UUID
) -> dict[str, Any]:
    execution = await db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id, WorkflowExecution.user_id == user_id
        )
    )
    if execution is None:
        raise NotFound("workflow execution not found")
    if execution.status in {"running", "queued", "awaiting_approval"}:
        execution.status = "paused"
        await db.flush()
        await audit_life(
            db, user_id, "workflow.execution.paused", "workflow_execution", str(execution_id)
        )
        await db.commit()
    return await get_execution_detail(db, user_id=user_id, execution_id=execution_id)


async def resume_execution(
    db: AsyncSession, *, user, execution_id: uuid.UUID, settings
) -> dict[str, Any]:
    execution = await db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id, WorkflowExecution.user_id == user.id
        )
    )
    if execution is None:
        raise NotFound("workflow execution not found")
    if execution.status != "paused":
        return await get_execution_detail(db, user_id=user.id, execution_id=execution_id)
    if await _autonomy_paused(db, user.id):
        raise Conflict("Autonomy is paused", code="AUTONOMY_PAUSED")
    execution.status = "running"
    await db.flush()
    workflow = None
    if execution.workflow_id is not None:
        workflow = await db.scalar(
            select(WorkflowDefinition).where(WorkflowDefinition.id == execution.workflow_id)
        )
    await advance(db, execution, workflow=workflow, user=user, settings=settings)
    await db.commit()
    return await get_execution_detail(db, user_id=user.id, execution_id=execution_id)


# ---------------------------------------------------------------------------
# Checkpoints
# ---------------------------------------------------------------------------


async def list_checkpoints(
    db: AsyncSession, *, user_id: uuid.UUID, status: str | None = None, limit: int = 50
) -> list[WorkflowApproval]:
    stmt = select(WorkflowApproval).where(WorkflowApproval.user_id == user_id)
    if status:
        stmt = stmt.where(WorkflowApproval.status == status)
    stmt = stmt.order_by(WorkflowApproval.created_at.desc()).limit(max(1, min(limit, 100)))
    return list((await db.scalars(stmt)).all())


async def approve_checkpoint(
    db: AsyncSession,
    *,
    user,
    checkpoint_id: uuid.UUID,
    settings,
    reauth_used: bool,
    note: str | None = None,
) -> dict[str, Any]:
    checkpoint = await db.scalar(
        select(WorkflowApproval)
        .where(WorkflowApproval.id == checkpoint_id, WorkflowApproval.user_id == user.id)
        .with_for_update()
    )
    if checkpoint is None:
        raise NotFound("checkpoint not found")
    if checkpoint.status != "pending":
        raise Conflict("checkpoint is no longer pending", code="CHECKPOINT_NOT_PENDING")
    if checkpoint.expires_at <= utcnow():
        checkpoint.status = "expired"
        await db.flush()
        raise Conflict("checkpoint has expired", code="CHECKPOINT_EXPIRED")

    execution = await db.scalar(
        select(WorkflowExecution).where(WorkflowExecution.id == checkpoint.execution_id)
    )
    if execution is None:
        raise NotFound("workflow execution not found")
    if execution.cancel_requested or execution.status == "cancelled":
        raise Conflict("workflow was cancelled", code="WORKFLOW_CANCELLED")
    if await _autonomy_paused(db, user.id):
        raise Conflict("Autonomy is paused; approval blocked", code="AUTONOMY_PAUSED")

    row = await db.scalar(
        select(WorkflowStepExecution).where(
            WorkflowStepExecution.execution_id == execution.id,
            WorkflowStepExecution.step_id == checkpoint.step_id,
        )
    )

    checkpoint.status = "approved"
    checkpoint.decided_at = utcnow()
    checkpoint.decided_by = user.id
    checkpoint.note = (note or "")[:400] or None
    await db.flush()

    if checkpoint.kind == "tool":
        if checkpoint.proposal_id is None:
            checkpoint.status = "rejected"
            raise Conflict("checkpoint has no proposal", code="CHECKPOINT_INVALID")
        proposal = await ai_execution.get_owned(
            db, user_id=user.id, proposal_id=checkpoint.proposal_id, lock=True
        )
        proposal = await ai_execution.approve(
            db, user_id=user.id, proposal_id=proposal.id, reauth_used=reauth_used, note=note
        )
        ctx = await _ctx(db, user, settings, execution)
        proposal = await ai_execution.execute_approved(db, ctx=ctx, proposal=proposal)
        if proposal.status == "executed":
            output = proposal.result or {}
            if row is not None:
                row.status = "completed"
                row.output = output
                row.finished_at = utcnow()
            context = dict(execution.context or {})
            context[checkpoint.step_id] = output
            execution.context = context
            await db.flush()
            execution.status = "running"
            await db.flush()
        else:
            if row is not None:
                row.status = "failed"
                row.error_code = proposal.error_code or "TOOL_FAILED"
                row.finished_at = utcnow()
            execution.status = "failed"
            execution.error = proposal.error_code
            execution.finished_at = utcnow()
            await db.flush()
            await audit_life(
                db,
                user.id,
                "workflow.execution.failed",
                "workflow_execution",
                str(execution.id),
                meta={"step": checkpoint.step_id, "error_code": proposal.error_code},
            )
            await db.commit()
            return await get_execution_detail(db, user_id=user.id, execution_id=execution.id)
    else:
        if row is not None:
            row.status = "completed"
            row.output = {"approved": True}
            row.finished_at = utcnow()
        context = dict(execution.context or {})
        context[checkpoint.step_id] = {"approved": True}
        execution.context = context
        execution.status = "running"
        await db.flush()

    await audit_life(
        db,
        user.id,
        "workflow.approval.approved",
        "workflow_execution",
        str(execution.id),
        meta={"step": checkpoint.step_id, "kind": checkpoint.kind},
    )

    workflow = None
    if execution.workflow_id is not None:
        workflow = await db.scalar(
            select(WorkflowDefinition).where(WorkflowDefinition.id == execution.workflow_id)
        )
    await advance(db, execution, workflow=workflow, user=user, settings=settings)
    await db.commit()
    return await get_execution_detail(db, user_id=user.id, execution_id=execution.id)


async def reject_checkpoint(
    db: AsyncSession, *, user_id: uuid.UUID, checkpoint_id: uuid.UUID, note: str | None = None
) -> dict[str, Any]:
    checkpoint = await db.scalar(
        select(WorkflowApproval)
        .where(WorkflowApproval.id == checkpoint_id, WorkflowApproval.user_id == user_id)
        .with_for_update()
    )
    if checkpoint is None:
        raise NotFound("checkpoint not found")
    if checkpoint.status != "pending":
        raise Conflict("checkpoint is no longer pending", code="CHECKPOINT_NOT_PENDING")

    checkpoint.status = "rejected"
    checkpoint.decided_at = utcnow()
    checkpoint.decided_by = user_id
    checkpoint.note = (note or "")[:400] or None

    execution = await db.scalar(
        select(WorkflowExecution).where(WorkflowExecution.id == checkpoint.execution_id)
    )
    if checkpoint.proposal_id is not None:
        try:  # noqa: SIM105
            await ai_execution.reject(
                db, user_id=user_id, proposal_id=checkpoint.proposal_id, note=note
            )
        except Exception:  # noqa: S110
            pass
    if execution is not None:
        row = await db.scalar(
            select(WorkflowStepExecution).where(
                WorkflowStepExecution.execution_id == execution.id,
                WorkflowStepExecution.step_id == checkpoint.step_id,
            )
        )
        if row is not None:
            row.status = "failed"
            row.error_code = "CHECKPOINT_REJECTED"
            row.finished_at = utcnow()
        execution.status = "failed"
        execution.error = "checkpoint rejected"
        execution.finished_at = utcnow()
        await db.flush()
        await audit_life(
            db,
            user_id,
            "workflow.approval.rejected",
            "workflow_execution",
            str(execution.id),
            meta={"step": checkpoint.step_id},
        )
        await notify(
            db,
            user_id,
            kind="workflow",
            title=f"Workflow rejected: {execution.workflow_name}",
            domain="workflows",
            source_ref=f"workflow_execution:{execution.id}",
        )
    await db.commit()
    return {"checkpoint_id": str(checkpoint_id), "status": "rejected"}


# ---------------------------------------------------------------------------
# Detail
# ---------------------------------------------------------------------------


async def get_execution_detail(
    db: AsyncSession, *, user_id: uuid.UUID, execution_id: uuid.UUID
) -> dict[str, Any]:
    execution = await db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.id == execution_id, WorkflowExecution.user_id == user_id
        )
    )
    if execution is None:
        raise NotFound("workflow execution not found")
    rows = await _step_rows(db, execution.id)
    checkpoints = list(
        (
            await db.scalars(
                select(WorkflowApproval)
                .where(WorkflowApproval.execution_id == execution.id)
                .order_by(WorkflowApproval.created_at.asc())
            )
        ).all()
    )
    return {
        "id": str(execution.id),
        "workflow_id": str(execution.workflow_id) if execution.workflow_id else None,
        "workflow_name": execution.workflow_name,
        "status": execution.status,
        "input": execution.input or {},
        "context": execution.context or {},
        "error": execution.error,
        "cancel_requested": execution.cancel_requested,
        "started_at": execution.started_at.isoformat(),
        "finished_at": execution.finished_at.isoformat() if execution.finished_at else None,
        "created_at": execution.created_at.isoformat(),
        "steps": [
            {
                "step_id": row.step_id,
                "status": row.status,
                "attempt": row.attempt,
                "output": row.output,
                "error_code": row.error_code,
                "error_message": row.error_message,
                "started_at": row.started_at.isoformat() if row.started_at else None,
                "finished_at": row.finished_at.isoformat() if row.finished_at else None,
            }
            for row in sorted(rows, key=lambda r: r.step_id)
        ],
        "checkpoints": [
            {
                "id": str(checkpoint.id),
                "step_id": checkpoint.step_id,
                "kind": checkpoint.kind,
                "title": checkpoint.title,
                "description": checkpoint.description,
                "status": checkpoint.status,
                "level": checkpoint.level,
                "risk": checkpoint.risk,
                "proposal_id": str(checkpoint.proposal_id) if checkpoint.proposal_id else None,
                "args_hash": checkpoint.args_hash,
                "expires_at": checkpoint.expires_at.isoformat(),
                "decided_at": checkpoint.decided_at.isoformat() if checkpoint.decided_at else None,
                "note": checkpoint.note,
            }
            for checkpoint in checkpoints
        ],
    }


async def list_executions(
    db: AsyncSession, *, user_id: uuid.UUID, status: str | None = None, limit: int = 50
) -> list[WorkflowExecution]:
    stmt = select(WorkflowExecution).where(WorkflowExecution.user_id == user_id)
    if status:
        stmt = stmt.where(WorkflowExecution.status == status)
    stmt = stmt.order_by(WorkflowExecution.created_at.desc()).limit(max(1, min(limit, 100)))
    return list((await db.scalars(stmt)).all())


async def run_template(
    db: AsyncSession, *, user, name: str, input: dict[str, Any], settings, trigger: str = "template"
) -> dict[str, Any]:
    from app.modules.workflows.templates import get_template

    template = get_template(name)
    if template is None:
        raise NotFound(f"workflow template not found: {name}")
    return await run_inline(
        db,
        user=user,
        name=template["name"],
        steps=template["steps"],
        input=input,
        settings=settings,
        trigger=trigger,
    )


async def emergency_stop(db: AsyncSession, *, user_id: uuid.UUID) -> dict[str, Any]:
    """Pause autonomy + cancel active workflows + kill NEXORA-launched processes."""
    from app.modules.computer.providers import LAUNCHED_PROCESSES, RUNNING_PROCESSES
    from app.modules.settings.models import UserSettings

    prefs = await db.get(UserSettings, user_id)
    if prefs is None:
        prefs = UserSettings(user_id=user_id)
        db.add(prefs)
        await db.flush()
    prefs.autonomy_paused = True

    active = list(
        (
            await db.scalars(
                select(WorkflowExecution).where(
                    WorkflowExecution.user_id == user_id,
                    WorkflowExecution.status.in_(
                        ["queued", "running", "awaiting_approval", "paused"]
                    ),
                )
            )
        ).all()
    )
    cancelled = 0
    for execution in active:
        execution.cancel_requested = True
        await _cancel(db, execution, reason="emergency stop")
        cancelled += 1

    killed = 0
    for registry in (RUNNING_PROCESSES, LAUNCHED_PROCESSES):
        for run_id, proc in list(registry.items()):
            try:  # noqa: SIM105
                proc.kill() if registry is RUNNING_PROCESSES else proc.terminate()
            except Exception:  # noqa: S110
                pass
            registry.pop(run_id, None)
            killed += 1

    await db.flush()
    await audit_life(
        db,
        user_id,
        "workflow.emergency_stop",
        "workflow",
        "emergency",
        meta={"cancelled": cancelled, "processes_killed": killed},
        level=3,
    )
    await notify(
        db,
        user_id,
        kind="workflow",
        title="Emergency stop engaged",
        body="Autonomy paused; active workflows cancelled.",
        domain="workflows",
        priority="high",
    )
    await db.commit()
    return {"autonomy_paused": True, "cancelled_workflows": cancelled, "processes_stopped": killed}
