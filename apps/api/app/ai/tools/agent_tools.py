# mypy: ignore-errors
"""Mission 15: AI tools that dispatch typed tasks to the paired Windows Local Agent.

The cloud never executes computer operations itself. These tools only enqueue
capabilities for the authenticated agent (see ``app/api/v1/computer_agent.py``)
and optionally wait briefly for the structured result. Mutating capabilities are
approval-gated proposals exactly like every other tool in the registry.
"""

from __future__ import annotations

import asyncio
import urllib.parse
from datetime import timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.ai.tools.base import ToolContext, ToolError
from app.core.authz import Level
from app.db.base import utcnow
from app.modules.computer.agent_policy import (
    CAPABILITIES,
    FOREGROUND_KEY_COMBOS,
    MEDIA_CONTROL_ACTIONS,
    is_denied_app_name,
    is_destructive_ui_label,
    level_for,
    validate_window_target_args,
)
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
    # Desktop-first by default: the Local Agent launches the installed
    # Windows/Store app and only falls back to the web version when no
    # desktop app exists. "web" is for explicit browser/website requests.
    target: Literal["desktop", "web"] = "desktop"


class AgentTaskArgs(_Base):
    capability: str = Field(min_length=1, max_length=80)
    args: dict[str, Any] = Field(default_factory=dict)


class OpenUrlArgs(_Base):
    url: str = Field(min_length=8, max_length=2000)


class YoutubeSearchArgs(_Base):
    query: str = Field(min_length=1, max_length=200)


class WindowTargetArgs(_Base):
    """Exact window identification (Step 5 precision targeting).

    At least one criterion is required. ``hwnd`` is the exact Win32 handle
    from ``computer.list_windows`` and never falls back to another window;
    combine it with ``pid``/``process``/``title_contains`` to cross-check.
    """

    process: str | None = Field(default=None, max_length=80)
    hwnd: int | None = Field(default=None, ge=1)
    pid: int | None = Field(default=None, ge=1)
    title_contains: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _require_target(self) -> WindowTargetArgs:
        if not any(
            value is not None and value != ""
            for value in (self.process, self.hwnd, self.pid, self.title_contains)
        ):
            raise ValueError(
                "A window target is required: pass process, hwnd, pid, or title_contains"
            )
        return self

    def to_args(self) -> dict[str, Any]:
        return {
            key: value
            for key, value in self.model_dump().items()
            if value is not None and value != ""
        }


class WindowActionArgs(WindowTargetArgs):
    action: str = Field(default="focus")

    @model_validator(mode="after")
    def _valid_action(self) -> WindowActionArgs:
        if self.action not in {"focus", "minimize", "maximize", "restore"}:
            raise ValueError("action must be focus, minimize, maximize, or restore")
        return self


class TypeIntoWindowArgs(WindowTargetArgs):
    text: str = Field(min_length=1, max_length=2000)


class WhatsappMessageArgs(_Base):
    contact: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=2000)


class WhatsappCallArgs(_Base):
    contact: str = Field(min_length=1, max_length=80)
    mode: Literal["voice", "video"] = "voice"


class UiElementsArgs(_Base):
    query: str | None = Field(default=None, max_length=80)
    limit: int = Field(default=60, ge=1, le=150)


class UiClickArgs(_Base):
    label: str = Field(min_length=1, max_length=80)


class TypeForegroundArgs(_Base):
    text: str = Field(min_length=1, max_length=2000)


class PressKeysArgs(_Base):
    keys: str = Field(min_length=1, max_length=40)


class ScrollArgs(_Base):
    dy: int = Field(default=-600, ge=-5000, le=5000)


class MediaControlArgs(_Base):
    action: Literal[
        "play_pause", "next", "previous", "volume_up", "volume_down", "mute"
    ]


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
    try:
        args = validate_window_target_args(capability, args)
    except ValueError as exc:
        raise ToolError("INVALID_WINDOW_TARGET", str(exc)) from exc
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
    if is_denied_app_name(args.name):
        raise ToolError(
            "APP_BLOCKED",
            "That is a system/shell executable and cannot be opened as an app.",
        )
    return await _enqueue(
        ctx, "app.open", {"name": args.name, "target": args.target}, wait=True
    )


async def open_url(ctx: ToolContext, args: OpenUrlArgs) -> dict[str, Any]:
    url = args.url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise ToolError("INVALID_URL", "Only http(s) URLs can be opened")
    return await _enqueue(ctx, "browser.open", {"url": url}, wait=True)


async def youtube_search(ctx: ToolContext, args: YoutubeSearchArgs) -> dict[str, Any]:
    """One-step 'open YouTube and search/play <query>' (single tool call)."""
    query = args.query.strip()
    if not query:
        raise ToolError("INVALID_QUERY", "youtube query must not be blank")
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query)
    return await _enqueue(ctx, "browser.open", {"url": url}, wait=True)


async def list_windows(ctx: ToolContext, args: AgentStatusArgs) -> dict[str, Any]:
    _ = args
    return await _enqueue(ctx, "window.list", {}, wait=True)


async def focus_window(ctx: ToolContext, args: WindowTargetArgs) -> dict[str, Any]:
    return await _enqueue(ctx, "window.focus", args.to_args(), wait=True)


async def window_action_tool(ctx: ToolContext, args: WindowActionArgs) -> dict[str, Any]:
    return await _enqueue(ctx, f"window.{args.action}", args.to_args(), wait=True)


async def type_into_window(ctx: ToolContext, args: TypeIntoWindowArgs) -> dict[str, Any]:
    # Level-2 capability: the registry obtained hash-bound owner approval
    # before this handler runs (same pattern as computer.agent_task), so the
    # task is queued directly for the Local Agent's fail-closed targeting.
    return await _enqueue(
        ctx,
        "input.type",
        {**args.to_args(), "text": args.text},
        wait=False,
    )


async def whatsapp_message_tool(ctx: ToolContext, args: WhatsappMessageArgs) -> dict[str, Any]:
    # Level-2 capability: registry approval happens before this handler; the
    # Local Agent then opens WhatsApp, searches the contact, and sends in one
    # clean task (no chained open/search/type steps, no text-only confirmations).
    return await _enqueue(
        ctx,
        "whatsapp.message",
        {"contact": args.contact.strip(), "message": args.message.strip()},
        wait=False,
    )


async def whatsapp_call_tool(ctx: ToolContext, args: WhatsappCallArgs) -> dict[str, Any]:
    # Level-2 capability: approval happens in the registry first; the agent
    # then focuses WhatsApp, searches the contact and clicks Voice/Video call.
    return await _enqueue(
        ctx,
        "whatsapp.call",
        {"contact": args.contact.strip(), "mode": args.mode},
        wait=False,
    )


async def active_window_tool(ctx: ToolContext, args: AgentStatusArgs) -> dict[str, Any]:
    _ = args
    return await _enqueue(ctx, "window.active", {}, wait=True)


async def ui_elements_tool(ctx: ToolContext, args: UiElementsArgs) -> dict[str, Any]:
    payload: dict[str, Any] = {"limit": args.limit}
    if args.query:
        payload["query"] = args.query.strip()
    return await _enqueue(ctx, "ui.elements", payload, wait=True)


async def ui_click_tool(ctx: ToolContext, args: UiClickArgs) -> dict[str, Any]:
    label = args.label.strip()
    if is_destructive_ui_label(label):
        raise ToolError(
            "UI_ACTION_BLOCKED",
            "That control is destructive and cannot be clicked automatically.",
        )
    return await _enqueue(ctx, "ui.click", {"label": label}, wait=True)


async def type_foreground_tool(ctx: ToolContext, args: TypeForegroundArgs) -> dict[str, Any]:
    # Level-2: registry approval first; agent re-verifies the foreground
    # window is not a protected system process before typing.
    return await _enqueue(
        ctx, "input.type_foreground", {"text": args.text}, wait=False
    )


async def press_keys_tool(ctx: ToolContext, args: PressKeysArgs) -> dict[str, Any]:
    keys = args.keys.strip()
    if keys not in FOREGROUND_KEY_COMBOS:
        raise ToolError(
            "KEYS_NOT_ALLOWED",
            f"Key combination not allowed: {keys}. Use an allowlisted combo "
            f"such as ^w (close tab), ^t (new tab), ^f (search), {{UP}}/{{DOWN}}.",
        )
    return await _enqueue(ctx, "input.press_keys", {"keys": keys}, wait=True)


async def scroll_tool(ctx: ToolContext, args: ScrollArgs) -> dict[str, Any]:
    return await _enqueue(ctx, "input.scroll", {"dy": args.dy}, wait=True)


async def media_control_tool(ctx: ToolContext, args: MediaControlArgs) -> dict[str, Any]:
    if args.action not in MEDIA_CONTROL_ACTIONS:
        raise ToolError("MEDIA_ACTION_NOT_ALLOWED", f"Unknown media action: {args.action}")
    return await _enqueue(ctx, "media.control", {"action": args.action}, wait=True)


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
        "Open ANY installed Windows application by name in ONE step (Docker "
        "Desktop, Cursor, VLC, Figma, OBS, Chrome, Edge, Firefox, VS Code, "
        "Notepad, WhatsApp, Facebook, Telegram, Discord, Spotify, Instagram, "
        "Explorer/File Manager, Calculator) — the Local Agent discovers it "
        "dynamically; system shells (cmd/PowerShell/Terminal) are blocked. "
        "DESKTOP-FIRST: target='desktop' (default) "
        "launches the installed Windows/Store app and only falls back to the web "
        "version when no desktop app exists; use target='web' ONLY when the user "
        "explicitly says web/browser/website/'in chrome'. Use this for EVERY "
        "'open <app>' request instead of computer.agent_task; for YouTube "
        "searches use computer.youtube_search instead.",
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
        "computer.youtube_search",
        "computer",
        "Open YouTube search results for a query in the owner's browser in ONE "
        "step. Use for EVERY 'open YouTube and search/play <song or query>' "
        "request instead of chaining open_app + browser calls.",
        1,
        YoutubeSearchArgs,
        youtube_search,
        False,
    ),
    (
        "computer.agent_task",
        "computer",
        "Request an approved computer capability ONLY for: file operations "
        "(list/read/write/rename/move/delete), closing apps, window management, "
        "typing, screenshots, terminal allowlist commands, WhatsApp drafts. Do NOT "
        "use to open apps or URLs (use computer.open_app / computer.open_url). "
        "For window/input capabilities pass exact targeting: hwnd (from "
        "computer.list_windows), pid, title_contains, and/or process.",
        2,
        AgentTaskArgs,
        agent_task,
        True,
    ),
    (
        "computer.list_windows",
        "computer",
        "List visible windows on the owner's computer with exact hwnd, pid, "
        "process, title, and is_foreground. Use this first to identify the "
        "exact window before focusing or typing into it.",
        1,
        AgentStatusArgs,
        list_windows,
        False,
    ),
    (
        "computer.focus_window",
        "computer",
        "Bring one exact window to the foreground by hwnd (preferred), pid, "
        "title_contains, or process. Never guesses a different window.",
        1,
        WindowTargetArgs,
        focus_window,
        False,
    ),
    (
        "computer.window_action",
        "computer",
        "Focus, minimize, maximize, or restore one exact window identified "
        "by hwnd/pid/title_contains/process (fail-closed, never guessed).",
        1,
        WindowActionArgs,
        window_action_tool,
        False,
    ),
    (
        "computer.whatsapp_message",
        "computer",
        "Send a WhatsApp message to a named contact in ONE step (the Local "
        "Agent opens WhatsApp, searches the contact, types and sends). "
        "Approval-gated (Level 2). Use for 'WhatsApp e <name> ke <message> dao' "
        "style requests instead of chaining open/search/type calls.",
        2,
        WhatsappMessageArgs,
        whatsapp_message_tool,
        True,
    ),
    (
        "computer.type_into_window",
        "computer",
        "Type text into one exact verified window (hwnd/pid/title_contains/"
        "process). Approval-gated (Level 2); the Local Agent re-verifies the "
        "target and foreground before sending any input.",
        2,
        TypeIntoWindowArgs,
        type_into_window,
        True,
    ),
    (
        "computer.whatsapp_call",
        "computer",
        "Start a WhatsApp voice or video call with a named contact in ONE "
        "step (agent focuses WhatsApp, searches the contact, clicks the "
        "call button). Approval-gated (Level 2). Use for 'call <name> on "
        "WhatsApp' / 'WhatsApp e <name> ke call koro' instead of opening "
        "WhatsApp first.",
        2,
        WhatsappCallArgs,
        whatsapp_call_tool,
        True,
    ),
    (
        "computer.active_window",
        "computer",
        "Report the Windows app/screen currently in the foreground (title, "
        "process, hwnd). Use when the user says 'this app/screen/tab' or "
        "asks what they are currently in. Read-only.",
        1,
        AgentStatusArgs,
        active_window_tool,
        False,
    ),
    (
        "computer.ui_elements",
        "computer",
        "List visible clickable/labelled controls (buttons, tabs, inputs) "
        "in the current foreground window via UI Automation, so you know "
        "what can be clicked. Optional query filters by label. Read-only.",
        1,
        UiElementsArgs,
        ui_elements_tool,
        False,
    ),
    (
        "computer.ui_click",
        "computer",
        "Click the visible foreground-window control with the given label "
        "(e.g. 'Send', 'Play', a tab name) using UI Automation — no screen "
        "coordinates. Destructive labels (delete/format/...) are blocked.",
        1,
        UiClickArgs,
        ui_click_tool,
        False,
    ),
    (
        "computer.type_foreground",
        "computer",
        "Type text into whatever Windows app is currently in the foreground "
        "(chat box, editor, search field). Approval-gated (Level 2). Use "
        "for 'type <text>' voice commands; for a specific other window use "
        "computer.type_into_window instead.",
        2,
        TypeForegroundArgs,
        type_foreground_tool,
        True,
    ),
    (
        "computer.press_keys",
        "computer",
        "Send an allowlisted key combination to the foreground window "
        "(^w close tab, ^t new tab, ^f search, ^a/^c/^v, {{UP}}/{{DOWN}}). "
        "Anything outside the allowlist is refused.",
        1,
        PressKeysArgs,
        press_keys_tool,
        False,
    ),
    (
        "computer.scroll",
        "computer",
        "Scroll the foreground window/app (negative dy scrolls down, "
        "positive up). Use for 'scroll down/up' in any app.",
        1,
        ScrollArgs,
        scroll_tool,
        False,
    ),
    (
        "computer.media_control",
        "computer",
        "System media transport keys: play_pause, next, previous, "
        "volume_up, volume_down, mute. Works in browsers, YouTube, Spotify "
        "and any media app without switching windows.",
        1,
        MediaControlArgs,
        media_control_tool,
        False,
    ),
]
