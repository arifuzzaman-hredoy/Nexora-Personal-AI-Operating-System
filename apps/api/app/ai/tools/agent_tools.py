# mypy: ignore-errors
"""Mission 15: AI tools that dispatch typed tasks to the paired Windows Local Agent.

The cloud never executes computer operations itself. These tools only enqueue
capabilities for the authenticated agent (see ``app/api/v1/computer_agent.py``)
and optionally wait briefly for the structured result. Mutating capabilities are
approval-gated proposals exactly like every other tool in the registry.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.ai.tools.base import ToolContext, ToolError
from app.core.authz import Level
from app.db.base import utcnow
from app.modules.computer.agent_policy import CAPABILITIES, level_for
from app.modules.computer.models import AgentTask
from app.modules.devices.models import Device

_ONLINE_WINDOW = timedelta(seconds=90)
_WAIT_SECONDS = 35.0
_WAIT_POLL = 0.5


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentStatusArgs(_Base):
    pass


class SystemInfoArgs(_Base):
    pass


class OpenAppArgs(_Base):
    name: str = Field(min_length=1, max_length=60)


class AgentTaskArgs(_Base):
    capability: str = Field(min_length=1, max_length=80)
    args: dict[str, Any] = Field(default_factory=dict)


class OpenUrlArgs(_Base):
    url: str = Field(min_length=8, max_length=2000)


async def _active_device(ctx: ToolContext) -> Device | None:
    return await ctx.db.scalar(
        select(Device)
        .where(
            Device.user_id == ctx.user.id,
            Device.agent_token_hash.is_not(None),
            Device.revoked_at.is_(None),
            Device.agent_paused_at.is_(None),
        )
        .order_by(Device.last_seen_at.desc().nulls_last())
        .limit(1)
    )


async def _enqueue(
    ctx: ToolContext, capability: str, args: dict[str, Any], *, wait: bool
) -> dict[str, Any]:
    level = level_for(capability)
    if level is None:
        raise ToolError("UNKNOWN_CAPABILITY", f"Unknown computer capability: {capability}")
    device = await _active_device(ctx)
    if device is None:
        raise ToolError(
            "AGENT_NOT_PAIRED",
            "No Windows Local Agent is paired. Pair it in NEXORA web (Settings → Integrations).",
        )
    online = (
        device.last_seen_at is not None
        and utcnow() - device.last_seen_at <= _ONLINE_WINDOW
    )
    if not online:
        raise ToolError(
            "AGENT_OFFLINE",
            "The Windows Local Agent is not running. Start it on your computer and try again.",
        )
    task = AgentTask(
        user_id=ctx.user.id,
        device_id=device.id,
        capability=capability,
        args=args,
        level=level,
        status="queued",
        expires_at=utcnow() + timedelta(hours=24),
        requested_by="ai",
    )
    ctx.db.add(task)
    await ctx.db.flush()
    task_id = task.id
    if not wait:
        return {"task_id": str(task_id), "status": "queued", "capability": capability}

    for _ in range(int(_WAIT_SECONDS / _WAIT_POLL)):
        await asyncio.sleep(_WAIT_POLL)
        await ctx.db.refresh(task)
        if task.status == "completed":
            return {
                "task_id": str(task_id),
                "status": "completed",
                "capability": capability,
                "result": task.result,
            }
        if task.status in {"failed", "cancelled", "expired"}:
            raise ToolError(
                task.error_code or "AGENT_TASK_FAILED",
                task.error_message or f"Task ended as {task.status}",
            )
    return {
        "task_id": str(task_id),
        "status": task.status,
        "capability": capability,
        "note": "Task is taking longer than expected; check the Computer Control page.",
    }


async def agent_status(ctx: ToolContext, args: AgentStatusArgs) -> dict[str, Any]:
    devices = list(
        (
            await ctx.db.scalars(
                select(Device)
                .where(Device.user_id == ctx.user.id)
                .order_by(Device.created_at.desc())
            )
        ).all()
    )
    now = utcnow()
    return {
        "agents": [
            {
                "id": str(d.id),
                "name": d.name,
                "paired": d.agent_token_hash is not None,
                "revoked": d.revoked_at is not None,
                "paused": d.agent_paused_at is not None,
                "online": bool(
                    d.revoked_at is None
                    and d.agent_token_hash
                    and d.last_seen_at
                    and now - d.last_seen_at <= _ONLINE_WINDOW
                ),
                "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
                "agent_version": d.agent_version,
            }
            for d in devices
        ],
        "computer_control_enabled": True,
    }


async def system_info(ctx: ToolContext, args: SystemInfoArgs) -> dict[str, Any]:
    return await _enqueue(ctx, "system.info", {}, wait=True)


async def open_app(ctx: ToolContext, args: OpenAppArgs) -> dict[str, Any]:
    return await _enqueue(ctx, "app.open", {"name": args.name}, wait=True)


async def open_url(ctx: ToolContext, args: OpenUrlArgs) -> dict[str, Any]:
    url = args.url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise ToolError("INVALID_URL", "Only http(s) URLs can be opened")
    return await _enqueue(ctx, "browser.open", {"url": url}, wait=True)


async def agent_task(ctx: ToolContext, args: AgentTaskArgs) -> dict[str, Any]:
    if args.capability not in CAPABILITIES:
        raise ToolError("UNKNOWN_CAPABILITY", f"Unknown computer capability: {args.capability}")
    # Mutating tool: the registry has already obtained hash-bound owner approval
    # before this handler can run, so the task is queued directly.
    return await _enqueue(ctx, args.capability, args.args, wait=False)


AGENT_TOOLS: list[tuple[str, str, str, Level, type[BaseModel], Any, bool]] = [
    (
        "computer.agent_status",
        "computer",
        "Show paired Windows Local Agents and whether they are online, paused, or revoked.",
        0,
        AgentStatusArgs,
        agent_status,
        False,
    ),
    (
        "computer.system_info",
        "computer",
        "Read live CPU/RAM/GPU/disk/OS/uptime from the owner's Windows computer. "
        "Use for ANY hardware, RAM, storage, CPU, GPU, OS or uptime question; "
        "read-only, needs no approval.",
        1,
        SystemInfoArgs,
        system_info,
        False,
    ),
    (
        "computer.open_app",
        "computer",
        "Open an application on the owner's Windows computer (Chrome, Edge, Firefox, "
        "VS Code, Notepad, WhatsApp, Explorer, Terminal, Docker Desktop, PowerShell, "
        "TikTok). Use this for EVERY request to open/launch an app instead of "
        "computer.agent_task.",
        1,
        OpenAppArgs,
        open_app,
        False,
    ),
    (
        "computer.open_url",
        "computer",
        "Open any http(s) website (YouTube, GitHub, TikTok web, portfolio...) in the "
        "owner's default browser on their Windows computer.",
        1,
        OpenUrlArgs,
        open_url,
        False,
    ),
    (
        "computer.agent_task",
        "computer",
        "Request an approved computer capability ONLY for: file operations "
        "(list/read/write/rename/move/delete), closing apps, window management, "
        "typing, screenshots, terminal allowlist commands, WhatsApp drafts. Do NOT "
        "use to open apps or URLs (use computer.open_app / computer.open_url).",
        2,
        AgentTaskArgs,
        agent_task,
        True,
    ),
]
