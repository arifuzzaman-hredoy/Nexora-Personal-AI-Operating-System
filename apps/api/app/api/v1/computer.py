# mypy: ignore-errors
"""Computer-control console API.

Console operations NEVER call providers directly; every operation routes
through the central tool registry + permission system. Read-only tools can be
invoked; mutating tools create hash-bound single-use approval proposals which
must be approved (with re-authentication) through `/approvals`. Emergency stop
halts autonomy + cancels active workflows + stops NEXORA-launched processes.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import AppSettings, CsrfProtected, CurrentUser, DbSession
from app.core.authz import Level, OperatingMode
from app.core.errors import ValidationFailed
from app.modules.ai import execution
from app.modules.computer import policy
from app.modules.computer.models import ComputerProcessRun
from app.modules.computer.providers import (
    ApplicationProvider,
    CloudProvider,
    DevelopmentProvider,
    TerminalProvider,
    get_browser_provider,
)

router = APIRouter(prefix="/computer", tags=["computer"])


class InvokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(..., min_length=1, max_length=120)
    args: dict[str, Any] = Field(default_factory=dict)


def _ctx(user, db, settings, *, run_id=None):
    from app.ai.tools.base import ToolContext

    prefs = None  # noqa: F841
    return ToolContext(
        db=db,
        user=user,
        app_settings=settings,
        mode=OperatingMode.MANUAL,
        autonomy_paused=False,
        run_id=run_id,
        conversation_id=None,
    )


async def _autonomy(db, user_id) -> bool:
    from app.modules.settings.models import UserSettings

    prefs = await db.get(UserSettings, user_id)
    return bool(prefs.autonomy_paused) if prefs else False


@router.get("/status")
async def computer_status(
    db: DbSession, user: CurrentUser, settings: AppSettings
) -> dict[str, Any]:
    from app.ai.tools.registry import tool_registry

    roots = policy.allowed_roots()
    providers: dict[str, Any] = {}
    providers["filesystem"] = {
        "available": bool(roots),
        "allowed_roots": [str(r) for r in roots],
        "protected_dirs": sorted(policy.PROTECTED_DIR_NAMES),
    }
    providers["terminal"] = {
        "available": True,
        "allowlisted_commands": [" ".join(prefix) for prefix in policy.ALLOWED_COMMANDS],
        "blocked_commands": sorted(policy.DANGEROUS_COMMANDS)[:50],
        "shell": False,
    }
    browser_info = await get_browser_provider().health_check()
    providers["browser"] = {
        "available": browser_info.available,
        "status": browser_info.status,
        "detail": browser_info.detail,
        "authorized_domains": policy.browser_allowed_domains(),
    }
    providers["applications"] = await ApplicationProvider().inspect_status()
    providers["development"] = await DevelopmentProvider().inspect_status()
    providers["cloud"] = await CloudProvider().inspect_status()

    autonomy_paused = await _autonomy(db, user.id)
    return {
        "enabled": settings.computer_control_enabled,
        "autonomy_paused": autonomy_paused,
        "emergency_stop": autonomy_paused,
        "permission_levels": [{"level": int(level), "name": level.name} for level in Level],
        "providers": providers,
        "tools": [spec.name for spec in tool_registry.all() if spec.pack == "computer"],
        "safety": {
            "unrestricted_shell": False,
            "unrestricted_remote_control": False,
            "deletion_tools": False,
            "protected_system_directories": True,
            "path_traversal_protection": True,
            "secret_redaction": True,
            "command_injection_protection": True,
            "approval_required_for_mutating": True,
            "single_use_approvals": True,
            "approval_expiration": True,
            "replay_protection": True,
            "reauthentication_for_sensitive_actions": True,
            "audit_logging": True,
            "webpage_content_untrusted": True,
            "memory_and_documents_cannot_grant_permissions": True,
        },
    }


@router.get("/processes")
async def processes(db: DbSession, user: CurrentUser, limit: int = 50) -> dict[str, Any]:
    nexora_rows = list(
        (
            await db.scalars(
                select(ComputerProcessRun)
                .where(ComputerProcessRun.user_id == user.id)
                .order_by(ComputerProcessRun.created_at.desc())
                .limit(max(1, min(limit, 100)))
            )
        ).all()
    )
    return {
        "nexora_runs": [
            {
                "id": str(row.id),
                "kind": row.kind,
                "name": row.name,
                "command_display": row.command_display,
                "status": row.status,
                "duration_ms": row.duration_ms,
                "started_at": row.started_at.isoformat(),
                "finished_at": row.finished_at.isoformat() if row.finished_at else None,
                "error_code": row.error_code,
            }
            for row in nexora_rows
        ],
        "system_processes": TerminalProvider().list_processes(limit=30),
        "note": "System processes list names + pids only; command lines and secrets are not exposed; only NEXORA-launched processes can be killed.",  # noqa: E501
    }


@router.post("/invoke")
async def invoke(
    payload: InvokeRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    """Route a console operation through the central tool registry."""
    from app.ai.tools.registry import tool_registry

    name = payload.tool
    spec = tool_registry.get(name)
    if spec is None:
        raise ValidationFailed(f"unknown tool: {name}")
    if (
        not name.startswith(("fs.", "terminal.", "browser.", "app.", "dev.", "cloud.", "computer."))
        and spec.pack != "computer"
    ):
        raise ValidationFailed("only computer-control tools can be invoked here")
    if (  # noqa: SIM102
        name.startswith("fs.")
        or name.startswith("terminal.")
        or name.startswith("browser.")
        or name.startswith("app.")
        or name.startswith("dev.")
        or name.startswith("cloud.")
    ):
        if spec.pack != "computer":
            raise ValidationFailed("unknown computer-control tool")

    args = payload.args or {}
    ctx = _ctx(user, db, settings)

    # Validate args against the tool schema up front for clear errors.
    try:
        spec.input_model.model_validate(args)
    except Exception as exc:
        raise ValidationFailed(f"invalid arguments for {name}") from exc

    if not spec.mutating:
        outcome = await tool_registry.invoke(ctx, name, args)
        await db.commit()
        return {
            "kind": "executed",
            "tool": name,
            "outcome": {
                "status": outcome.status,
                "result": outcome.result,
                "error_code": outcome.error_code,
                "error_message": outcome.error_message,
            },
        }

    # Mutating: create an approval proposal; NOTHING executes without approval.
    if await _autonomy(db, user.id):
        return {"kind": "blocked", "reason": "AUTONOMY_PAUSED", "tool": name}
    proposal = await execution.create_proposal(
        db,
        user_id=user.id,
        run_id=None,
        conversation_id=None,
        spec=spec,
        args=args,
        ttl_hours=settings.ai_proposal_ttl_hours,
    )
    await db.commit()
    return {
        "kind": "proposal",
        "tool": name,
        "proposal_id": str(proposal.id),
        "args_hash": proposal.args_hash,
        "level": proposal.level,
        "risk": proposal.risk,
        "preview_md": proposal.preview_md,
        "expires_at": proposal.expires_at.isoformat(),
        "note": "Awaiting explicit user approval (with re-authentication); single-use; nothing has executed.",  # noqa: E501
    }


@router.get("/approvals")
async def computer_approvals(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    """Computer-control approval center slice."""
    pending = await execution.list_pending(db, user_id=user.id)
    rows = [
        p
        for p in pending
        if p.tool.startswith(("fs.", "terminal.", "browser.", "app.", "dev.", "cloud."))
    ]
    return [
        {
            "id": str(row.id),
            "tool": row.tool,
            "level": row.level,
            "risk": row.risk,
            "preview_md": row.preview_md,
            "args_hash": row.args_hash,
            "expires_at": row.expires_at.isoformat(),
            "status": row.status,
        }
        for row in rows
    ]


@router.post("/emergency-stop")
async def emergency_stop(db: DbSession, user: CurrentUser, _csrf: CsrfProtected) -> dict[str, Any]:
    """Stop everything safely. Pause autonomy + cancel workflows + stop NEXORA processes."""
    from app.modules.workflows.service import emergency_stop as _stop

    return await _stop(db, user_id=user.id)


@router.get("/allowed-directories")
async def allowed_directories(user: CurrentUser) -> dict[str, Any]:
    """List allowlisted roots (no scanning); protected + secret patterns summary."""
    return {
        "allowed_roots": [str(root) for root in policy.allowed_roots()],
        "protected_dir_names": sorted(policy.PROTECTED_DIR_NAMES),
        "secret_file_patterns": len(policy.SECRET_FILE_PATTERNS),
        "note": "Only allowlisted directories are reachable; no arbitrary private-folder scanning; secrets blocked.",  # noqa: E501
    }
