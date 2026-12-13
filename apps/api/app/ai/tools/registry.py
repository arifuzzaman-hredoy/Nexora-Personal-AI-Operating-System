"""Central tool registry: the only path to a tool handler.

Nothing else in the codebase may call a tool handler directly. Every invocation
passes argument validation, permission checks, the approval-hash check, the
emergency pause, a per-tool timeout, and audit/execution recording.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterable
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.hashing import tool_args_hash
from app.ai.providers.base import ToolSpec
from app.ai.tools.base import (
    ToolContext,
    ToolError,
    ToolOutcome,
    ToolSpecification,
)
from app.ai.tools.builtin import BUILTIN_TOOLS
from app.core.authz import PermissionContext, Role
from app.core.errors import PermissionDenied
from app.core.logging import get_logger
from app.db.base import utcnow
from app.modules.ai.models import ActionProposal, ToolDefinition, ToolExecution
from app.modules.audit import service as audit

logger = get_logger("nexora.ai.tools")


def _builtin_registry() -> dict[str, ToolSpecification]:
    specs: dict[str, ToolSpecification] = {}
    for name, pack, description, level, model, handler, mutating in BUILTIN_TOOLS:
        specs[name] = ToolSpecification(
            name=name,
            pack=pack,
            description=description,
            level=level,
            input_model=model,
            handler=handler,
            mutating=mutating,
            requires_approval=mutating,
        )

    # Phase 4 + Phase 5 extension tools (same enforcement, same catalogue).
    from app.ai.tools.agent_tools import AGENT_TOOLS
    from app.ai.tools.computer_tools import COMPUTER_TOOLS
    from app.ai.tools.life_tools import LIFE_TOOLS
    from app.ai.tools.workflow_tools import WORKFLOW_TOOLS

    for name, pack, description, level, ext_model, handler, mutating in (
        *LIFE_TOOLS,
        *COMPUTER_TOOLS,
        *WORKFLOW_TOOLS,
        *AGENT_TOOLS,
    ):
        if name in specs:
            raise ValueError(f"duplicate tool registration: {name}")
        specs[name] = ToolSpecification(
            name=name,
            pack=pack,
            description=description,
            level=level,
            input_model=ext_model,
            handler=handler,
            mutating=mutating,
            requires_approval=mutating,
            timeout_seconds=_TOOL_TIMEOUTS.get(name, 10.0),
        )
    return specs


# Per-tool timeouts; default registry timeout is 10s, which is too short for
# controlled terminal commands, test runs, builds, and workflow steps.
_TOOL_TIMEOUTS: dict[str, float] = {
    "terminal.run": 330.0,
    "computer.system_info": 45.0,
    # PC control must report back fast: agent-side launches are detached,
    # so 25s is generous headroom without letting a stalled claim hang
    # the chat stream (observed live as TOOL_TIMEOUT at the 10s default).
    "computer.open_app": 25.0,
    "computer.open_url": 25.0,
    "computer.youtube_search": 25.0,
    "computer.whatsapp_message": 25.0,
    "computer.list_windows": 25.0,
    "computer.focus_window": 25.0,
    "computer.window_action": 25.0,
    "computer.type_into_window": 25.0,
    "dev.test": 320.0,
    "dev.build": 320.0,
    "dev.server_start": 30.0,
    "dev.server_stop": 30.0,
    "workflow.run": 600.0,
    "academics.generate_study_plan": 30.0,
    "proactive.scan": 30.0,
    "life.prepare_week": 30.0,
    "analytics.overview": 30.0,
    "app.open_project": 30.0,
    "app.launch": 30.0,
}


class ToolRegistry:
    def __init__(self, specs: Iterable[ToolSpecification] | None = None) -> None:
        self._specs = {spec.name: spec for spec in (specs or _builtin_registry().values())}

    def get(self, name: str) -> ToolSpecification | None:
        return self._specs.get(name)

    def all(self) -> list[ToolSpecification]:
        return sorted(self._specs.values(), key=lambda spec: spec.name)

    def for_packs(self, packs: Iterable[str] | None) -> list[ToolSpecification]:
        if packs is None:
            return self.all()
        allowed = set(packs)
        return [spec for spec in self.all() if spec.pack in allowed]

    def provider_specs(self, packs: Iterable[str] | None = None) -> tuple[ToolSpec, ...]:
        return tuple(
            ToolSpec(name=spec.name, description=spec.description, parameters=spec.json_schema())
            for spec in self.for_packs(packs)
        )

    async def sync_catalog(self, db: AsyncSession) -> int:
        """Insert catalogue rows for tools that are missing. Never overwrites flags."""
        existing = set((await db.scalars(select(ToolDefinition.name))).all())
        created = 0
        for spec in self.all():
            if spec.name in existing:
                continue
            db.add(
                ToolDefinition(
                    name=spec.name,
                    pack=spec.pack,
                    description=spec.description,
                    level=int(spec.level),
                    mutating=spec.mutating,
                    requires_approval=spec.requires_approval,
                    input_schema=spec.json_schema(),
                    is_enabled=True,
                )
            )
            created += 1
        if created:
            await db.flush()
        return created

    async def _enabled(self, db: AsyncSession, name: str) -> bool:
        value = await db.scalar(
            select(ToolDefinition.is_enabled).where(ToolDefinition.name == name)
        )
        return True if value is None else bool(value)

    async def invoke(
        self,
        ctx: ToolContext,
        name: str,
        args: dict[str, Any],
        *,
        proposal: ActionProposal | None = None,
        approved: bool = False,
    ) -> ToolOutcome:
        started = time.perf_counter()
        spec = self._specs.get(name)
        args_hash = tool_args_hash(name, args)

        def elapsed() -> int:
            return int((time.perf_counter() - started) * 1000)

        async def deny(code: str, level: int = 0, message: str | None = None) -> ToolOutcome:
            await self._record(
                ctx,
                name=name,
                args_hash=args_hash,
                level=level,
                status="denied",
                error_code=code,
                duration_ms=elapsed(),
                proposal_id=proposal.id if proposal else None,
            )
            return ToolOutcome(status="denied", error_code=code, error_message=message)

        if spec is None:
            return await deny("TOOL_NOT_FOUND", message=f"Unknown tool: {name}")
        if not await self._enabled(ctx.db, name):
            return await deny("TOOL_DISABLED", level=int(spec.level))

        try:
            parsed = spec.input_model.model_validate(args)
        except ValidationError as exc:
            # Field paths only; never echo the submitted values.
            fields = [".".join(str(part) for part in error["loc"]) for error in exc.errors()]
            return await deny(
                "TOOL_ARGUMENT_INVALID",
                level=int(spec.level),
                message=f"Invalid arguments for {name}: {', '.join(fields) or 'schema mismatch'}",
            )

        try:
            role = Role(ctx.user.role)
        except ValueError:
            role = Role.VIEWER
        permission = PermissionContext(user_id=str(ctx.user.id), role=role, mode=ctx.mode)
        try:
            if spec.mutating:
                if ctx.autonomy_paused:
                    return await deny("AUTONOMY_PAUSED", level=int(spec.level))
                if not approved or proposal is None:
                    return await deny("APPROVAL_REQUIRED", level=int(spec.level))
                if proposal.status != "approved":
                    return await deny("PROPOSAL_NOT_APPROVED", level=int(spec.level))
                if proposal.tool != name or proposal.args_hash != args_hash:
                    return await deny("PROPOSAL_MISMATCH", level=int(spec.level))
                if proposal.expires_at <= utcnow():
                    proposal.status = "expired"
                    await ctx.db.flush()
                    return await deny("PROPOSAL_EXPIRED", level=int(spec.level))
                permission.require(spec.level, approved=True)
            else:
                permission.require(spec.level)
        except PermissionDenied as exc:
            return await deny(exc.code, level=int(spec.level), message=exc.message)

        try:
            async with asyncio.timeout(spec.timeout_seconds):
                result = await spec.handler(ctx, parsed)
            status, code, message = "ok", None, None
        except TimeoutError:
            result, status, code, message = None, "error", "TOOL_TIMEOUT", "Tool timed out"
        except ToolError as exc:
            result, status, code, message = None, "error", exc.code, exc.message
        except Exception:
            logger.exception("tool_handler_failed", tool=name)
            result, status, code, message = None, "error", "TOOL_FAILED", "Tool execution failed"

        await self._record(
            ctx,
            name=name,
            args_hash=args_hash,
            level=int(spec.level),
            status=status,
            error_code=code,
            duration_ms=elapsed(),
            proposal_id=proposal.id if proposal else None,
            result=result if status == "ok" else None,
        )
        return ToolOutcome(
            status=status,
            result=result,
            error_code=code,
            error_message=message,
        )

    async def _record(
        self,
        ctx: ToolContext,
        *,
        name: str,
        args_hash: str,
        level: int,
        status: str,
        error_code: str | None,
        duration_ms: int,
        proposal_id: Any = None,
        result: dict[str, Any] | None = None,
    ) -> None:
        ctx.db.add(
            ToolExecution(
                proposal_id=proposal_id,
                run_id=ctx.run_id,
                user_id=ctx.user.id,
                tool=name,
                args_hash=args_hash,
                status=status,
                result=result,
                error_code=error_code,
                duration_ms=duration_ms,
            )
        )
        await ctx.db.flush()
        await audit.record(
            ctx.db,
            actor_type="agent",
            actor_id=str(ctx.user.id),
            action="tool.invoke",
            outcome="allowed" if status == "ok" else ("denied" if status == "denied" else "failed"),
            target_type="tool",
            target_id=name,
            level=level,
            run_id=str(ctx.run_id) if ctx.run_id else None,
            meta={
                "args_hash": args_hash,
                "duration_ms": duration_ms,
                "error_code": error_code,
            },
        )


tool_registry = ToolRegistry()
