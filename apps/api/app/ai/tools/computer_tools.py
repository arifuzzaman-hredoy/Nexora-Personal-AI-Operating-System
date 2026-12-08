# mypy: ignore-errors
"""Phase 5 computer-control tools.

Every operation passes through the central tool registry + permission system
(L0-L5); mutating operations are approval-gated proposals and can never execute
without hash-bound single-use user approval. Policy checks inside providers are
defense-in-depth on top of registry checks. Nothing here provides unrestricted
remote control; nothing deletes important files; nothing runs unrestricted
shell; protected system directories are blocked; secrets are scrubbed.
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.tools.base import ToolContext, ToolError
from app.core.authz import Level
from app.core.config import get_settings
from app.db.base import utcnow
from app.modules.audit import service as audit
from app.modules.computer import policy
from app.modules.computer.models import ComputerProcessRun
from app.modules.computer.providers import (
    ApplicationProvider,
    CloudProvider,
    DevelopmentProvider,
    FileSystemProvider,
    TerminalProvider,
    get_browser_provider,
)


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _deny(exc: policy.PolicyViolation) -> ToolError:
    return ToolError(exc.code, exc.message)


def _enabled() -> None:
    if not get_settings().computer_control_enabled:
        raise ToolError("COMPUTER_CONTROL_DISABLED", "Computer control is disabled")


async def _audit_computer(
    ctx: ToolContext,
    action: str,
    target: str,
    meta: dict[str, Any] | None = None,
    outcome="allowed",
) -> None:
    await audit.record(
        ctx.db,
        actor_type="agent",
        actor_id=str(ctx.user.id),
        action=action,
        outcome=outcome,  # type: ignore[arg-type]
        target_type="computer",
        target_id=target[:60],
        level=1,
        run_id=str(ctx.run_id) if ctx.run_id else None,
        meta=meta or {},
    )


def _run(operation):  # decorator converting PolicyViolation → ToolError
    async def wrapper(ctx: ToolContext, args: BaseModel) -> dict[str, Any]:
        _enabled()
        try:
            return await operation(ctx, args)
        except policy.PolicyViolation as exc:
            await _audit_computer(
                ctx,
                f"computer.{operation.__name__}.denied",
                "policy",
                {"code": exc.code},
                outcome="denied",
            )
            raise _deny(exc) from exc
        except ToolError:
            raise
        except FileNotFoundError as exc:
            raise ToolError("NOT_FOUND", "path not found") from exc
        except PermissionError as exc:
            raise ToolError("PERMISSION_DENIED", "operating-system permission denied") from exc

    wrapper.__name__ = operation.__name__
    return wrapper


FS = FileSystemProvider()
TERMINAL = TerminalProvider()
APPS = ApplicationProvider()
DEV = DevelopmentProvider()
CLOUD = CloudProvider()


# ---------------------------------------------------------------------------
# File-system tools
# ---------------------------------------------------------------------------


class _FsBrowse(_Base):
    path: str | None = Field(None, max_length=4000)
    limit: int = Field(200, ge=1, le=500)


@_run
async def fs_browse(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsBrowse.model_validate(raw.model_dump())
    return FS.browse(args.path, limit=args.limit)


class _FsSearch(_Base):
    query: str = Field(..., min_length=1, max_length=200)
    path: str | None = Field(None, max_length=4000)
    limit: int = Field(50, ge=1, le=200)


@_run
async def fs_search(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsSearch.model_validate(raw.model_dump())
    return FS.search(args.query, args.path, limit=args.limit)


class _FsPath(_Base):
    path: str = Field(..., min_length=1, max_length=4000)


@_run
async def fs_metadata(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsPath.model_validate(raw.model_dump())
    return FS.metadata(args.path)


class _FsRead(_Base):
    path: str = Field(..., min_length=1, max_length=4000)
    max_bytes: int = Field(1_000_000, ge=1, le=1_000_000)


@_run
async def fs_read(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsRead.model_validate(raw.model_dump())
    return FS.read(args.path, max_bytes=args.max_bytes)


class _FsCreate(_Base):
    path: str = Field(..., min_length=1, max_length=4000)
    content: str = Field("", max_length=1_000_000)
    overwrite: bool = False


@_run
async def fs_create_file(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsCreate.model_validate(raw.model_dump())
    result = FS.create_file(args.path, args.content, overwrite=args.overwrite)
    await _audit_computer(ctx, "computer.fs.create", args.path, {"backup": result.get("backup")})
    return result


class _FsEdit(_Base):
    path: str = Field(..., min_length=1, max_length=4000)
    new_content: str = Field("", max_length=1_000_000)
    find: str | None = Field(None, max_length=1_000_000)
    replace: str | None = Field(None, max_length=1_000_000)


@_run
async def fs_edit_file(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsEdit.model_validate(raw.model_dump())
    result = FS.edit_file(args.path, args.new_content, find=args.find, replace=args.replace)
    await _audit_computer(ctx, "computer.fs.edit", args.path, {"backup": result.get("backup")})
    return result


class _FsRename(_Base):
    path: str = Field(..., min_length=1, max_length=4000)
    new_name: str = Field(..., min_length=1, max_length=255)


@_run
async def fs_rename(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsRename.model_validate(raw.model_dump())
    result = FS.rename(args.path, args.new_name)
    await _audit_computer(ctx, "computer.fs.rename", args.path, {"to": result.get("to")})
    return result


class _FsMoveCopy(_Base):
    source: str = Field(..., min_length=1, max_length=4000)
    destination: str = Field(..., min_length=1, max_length=4000)


@_run
async def fs_move(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsMoveCopy.model_validate(raw.model_dump())
    result = FS.move(args.source, args.destination)
    await _audit_computer(
        ctx,
        "computer.fs.move",
        args.source,
        {"to": result.get("to"), "backup": result.get("backup")},
    )
    return result


@_run
async def fs_copy(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsMoveCopy.model_validate(raw.model_dump())
    result = FS.copy(args.source, args.destination)
    await _audit_computer(ctx, "computer.fs.copy", args.source, {"to": result.get("to")})
    return result


@_run
async def fs_create_folder(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsPath.model_validate(raw.model_dump())
    result = FS.create_folder(args.path)
    await _audit_computer(ctx, "computer.fs.create_folder", args.path)
    return result


class _FsArchive(_Base):
    source: str = Field(..., min_length=1, max_length=4000)
    destination_zip: str = Field(..., min_length=1, max_length=4000)


@_run
async def fs_archive(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _FsArchive.model_validate(raw.model_dump())
    result = FS.archive(args.source, args.destination_zip)
    await _audit_computer(
        ctx, "computer.fs.archive", args.source, {"archive": result.get("archive")}
    )
    return result


# ---------------------------------------------------------------------------
# Terminal
# ---------------------------------------------------------------------------


class _TerminalRun(_Base):
    command: str = Field(..., min_length=1, max_length=2000)
    working_directory: str | None = Field(None, max_length=4000)
    timeout_seconds: float | None = Field(None, ge=1, le=300)
    output_limit: int | None = Field(None, ge=500, le=200_000)


@_run
async def terminal_run(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _TerminalRun.model_validate(raw.model_dump())
    run_recorder = _make_recorder(ctx)

    async def recorder(run_id: str, event: str, payload: dict[str, Any]) -> None:
        await run_recorder(run_id, event, payload)

    try:
        result = await TERMINAL.run(
            args.command,
            working_directory=args.working_directory,
            timeout_seconds=args.timeout_seconds or get_settings().computer_command_timeout_seconds,
            output_limit=args.output_limit,
            run_recorder=recorder,
            user_id=ctx.user.id,
        )
    except policy.PolicyViolation as exc:
        await _record_denied_run(ctx, args.command, exc)
        raise
    await _audit_computer(
        ctx,
        "computer.terminal.run",
        args.command[:200],
        {"run_id": result.get("run_id"), "exit_code": result.get("exit_code")},
    )
    return result


def _make_recorder(ctx: ToolContext):
    async def recorder(run_id: str, event: str, payload: dict[str, Any]) -> None:
        try:
            run_uuid = uuid.UUID(run_id)
        except ValueError:
            return
        if event == "started":
            ctx.db.add(
                ComputerProcessRun(
                    id=run_uuid,
                    user_id=ctx.user.id,
                    kind="command",
                    name=str(payload.get("command", ""))[:300],
                    command_display=str(payload.get("command", ""))[:2000],
                    cwd_alias=str(payload.get("cwd", ""))[:300],
                    status="running",
                    started_at=utcnow(),
                )
            )
            await ctx.db.flush()
        elif event == "finished":
            row = await ctx.db.get(ComputerProcessRun, run_uuid)
            if row is not None:
                row.status = (
                    "failed"
                    if (payload.get("exit_code") not in (0, None)) or payload.get("timed_out")
                    else "completed"
                )
                if payload.get("timed_out"):
                    row.status = "killed"
                    row.error_code = "TIMEOUT"
                row.duration_ms = int(payload.get("duration_ms") or 0)
                row.output_truncated = bool(
                    payload.get("stdout_truncated") or payload.get("stderr_truncated")
                )
                row.finished_at = utcnow()
                await ctx.db.flush()

    return recorder


async def _record_denied_run(ctx: ToolContext, command: str, exc: policy.PolicyViolation) -> None:
    from app.core.ids import uuid7

    ctx.db.add(
        ComputerProcessRun(
            id=uuid7(),
            user_id=ctx.user.id,
            kind="command",
            name="denied",
            command_display=policy.redact_secrets(command[:500]),
            status="denied",
            error_code=exc.code,
            started_at=utcnow(),
            finished_at=utcnow(),
        )
    )
    await ctx.db.flush()


class _TerminalCancel(_Base):
    run_id: str = Field(..., max_length=64)


@_run
async def terminal_cancel(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _TerminalCancel.model_validate(raw.model_dump())
    cancelled = await TERMINAL.cancel(args.run_id)
    await _audit_computer(ctx, "computer.terminal.cancel", args.run_id, {"cancelled": cancelled})
    return {"run_id": args.run_id, "cancelled": cancelled}


# ---------------------------------------------------------------------------
# Browser automation
# ---------------------------------------------------------------------------


class _BrowserOpen(_Base):
    url: str = Field(..., max_length=2000)


class _BrowserExtract(_Base):
    query: str = Field(..., max_length=500)


@_run
async def browser_open(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _BrowserOpen.model_validate(raw.model_dump())
    checked = policy.validate_browser_url(args.url)
    provider = get_browser_provider()
    result = await provider.open(checked)
    await _audit_computer(ctx, "computer.browser.open", checked[:200], {"domain_authorized": True})
    return result


@_run
async def browser_navigate(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _BrowserOpen.model_validate(raw.model_dump())
    checked = policy.validate_browser_url(args.url)
    provider = get_browser_provider()
    return await provider.navigate(checked)


@_run
async def browser_read(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    provider = get_browser_provider()
    return await provider.read_page()


@_run
async def browser_extract(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _BrowserExtract.model_validate(raw.model_dump())
    provider = get_browser_provider()
    return await provider.extract(args.query)


@_run
async def browser_capture(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    provider = get_browser_provider()
    return await provider.capture_state()


class _BrowserConfirm(_Base):
    url: str = Field(..., max_length=2000)
    confirmation: bool = False
    description: str = Field("", max_length=500)


@_run
async def browser_guarded_action(
    ctx: ToolContext, raw: BaseModel, *, action: str = "submit"
) -> dict[str, Any]:  # pragma: no cover
    args = _BrowserConfirm.model_validate(raw.model_dump())
    policy.validate_browser_url(args.url)
    if policy.check_browser_action(action) and not args.confirmation:
        raise ToolError("CONFIRMATION_REQUIRED", f"{action} requires explicit confirmation")
    raise ToolError(
        "LIVE_VERIFICATION_PENDING", "guarded browser actions are not enabled in the mock adapter"
    )


# ---------------------------------------------------------------------------
# Application management
# ---------------------------------------------------------------------------


class _AppInspect(_Base):
    tool: str = Field(..., max_length=60)


@_run
async def app_list_processes(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return {
        "processes": APPS.list_processes(limit=50),
        "note": "names + pids only; no command lines; no secrets",
    }


@_run
async def app_inspect(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _AppInspect.model_validate(raw.model_dump())
    return await APPS.inspect_tool(args.tool)


@_run
async def app_status(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    info = await APPS.health_check()
    return {
        "name": info.name,
        "kind": info.kind,
        "available": info.available,
        "status": info.status,
        **await APPS.inspect_status(),
    }


class _OpenProject(_Base):
    project_directory: str = Field(..., min_length=1, max_length=4000)
    app: str = Field("code", max_length=32)


@_run
async def app_open_project(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _OpenProject.model_validate(raw.model_dump())
    result = await APPS.open_project(args.project_directory, app=args.app)
    await _audit_computer(ctx, "computer.app.open_project", args.project_directory)
    return result


class _AppLaunch(_Base):
    app: str = Field(..., max_length=32)
    target_path: str | None = Field(None, max_length=4000)


@_run
async def app_launch(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _AppLaunch.model_validate(raw.model_dump())
    result = await APPS.launch(args.app, target_path=args.target_path)
    await _audit_computer(ctx, "computer.app.launch", args.app)
    return result


class _AppClose(_Base):
    run_id: str = Field(..., max_length=64)


@_run
async def app_close(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _AppClose.model_validate(raw.model_dump())
    closed = await APPS.close(args.run_id)  # only NEXORA-launched processes
    await _audit_computer(ctx, "computer.app.close", args.run_id, {"closed": closed})
    return {"run_id": args.run_id, "closed": closed}


# ---------------------------------------------------------------------------
# Development environment
# ---------------------------------------------------------------------------


class _DevCwd(_Base):
    working_directory: str | None = Field(None, max_length=4000)


@_run
async def dev_git_status(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevCwd.model_validate(raw.model_dump())
    return await DEV.git_status(args.working_directory)


@_run
async def dev_git_branch(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevCwd.model_validate(raw.model_dump())
    return await DEV.git_branch(args.working_directory)


class _DevLog(_Base):
    working_directory: str | None = Field(None, max_length=4000)
    limit: int = Field(20, ge=1, le=100)


@_run
async def dev_git_commit_summary(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevLog.model_validate(raw.model_dump())
    return await DEV.git_commit_summary(args.working_directory, args.limit)


@_run
async def dev_git_diff_summary(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevCwd.model_validate(raw.model_dump())
    return await DEV.git_diff_summary(args.working_directory)


class _GitCommit(_Base):
    message: str = Field(..., min_length=1, max_length=500)
    working_directory: str | None = Field(None, max_length=4000)


@_run
async def dev_git_commit(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _GitCommit.model_validate(raw.model_dump())
    result = await DEV.git_commit(args.message, args.working_directory)
    await _audit_computer(
        ctx, "computer.dev.git_commit", args.message[:120], {"exit_code": result.get("exit_code")}
    )
    return result


class _DevServerStart(_Base):
    working_directory: str | None = Field(None, max_length=4000)
    app: str = Field("npm_run_dev", max_length=32)


@_run
async def dev_server_start(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevServerStart.model_validate(raw.model_dump())
    result = await DEV.dev_server_start(args.working_directory, app=args.app)
    await _audit_computer(ctx, "computer.dev.server_start", result.get("working_directory", ""))
    return result


class _DevServerStop(_Base):
    run_id: str = Field(..., max_length=64)


@_run
async def dev_server_stop(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevServerStop.model_validate(raw.model_dump())
    stopped = await DEV.dev_server_stop(args.run_id)
    await _audit_computer(ctx, "computer.dev.server_stop", args.run_id, {"stopped": stopped})
    return {"run_id": args.run_id, "stopped": stopped}


@_run
async def dev_server_status(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return {"servers": DEV.dev_server_status()}


class _DevTest(_Base):
    working_directory: str | None = Field(None, max_length=4000)
    test_command: str | None = Field(None, max_length=500)


@_run
async def dev_test(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevTest.model_validate(raw.model_dump())
    return await DEV.run_tests(args.working_directory, args.test_command)


@_run
async def dev_build(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevCwd.model_validate(raw.model_dump())
    return await DEV.run_build(args.working_directory)


@_run
async def dev_docker_status(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return await DEV.docker_status()


@_run
async def dev_container_status(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return await DEV.container_status()


class _DevLogs(_Base):
    path: str = Field(..., max_length=4000)
    lines: int = Field(100, ge=1, le=500)


@_run
async def dev_logs(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _DevLogs.model_validate(raw.model_dump())
    return await DEV.logs_inspect(args.path, lines=args.lines)


# ---------------------------------------------------------------------------
# Cloud & server (read-only; honestly mocked without authorized credentials)
# ---------------------------------------------------------------------------


class _CloudService(_Base):
    service: str | None = Field(None, max_length=120)


@_run
async def cloud_aws_inspect(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _CloudService.model_validate(raw.model_dump())
    return await CLOUD.aws_inspect(args.service)


@_run
async def cloud_vercel_inspect(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return await CLOUD.vercel_inspect()


@_run
async def cloud_cloudflare_dns(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return await CLOUD.cloudflare_dns_inspect()


@_run
async def cloud_vps_health(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return await CLOUD.vps_health()


@_run
async def cloud_service_status(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _CloudService.model_validate(raw.model_dump())
    return await CLOUD.service_status(args.service)


@_run
async def cloud_logs(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return await CLOUD.logs()


@_run
async def cloud_resource_monitor(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    _ = raw
    return await CLOUD.resource_monitor()


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------

PACK = "computer"

COMPUTER_TOOLS: list[tuple[str, str, str, Level, type[BaseModel], Any, bool]] = [
    # file system
    (
        "fs.browse",
        PACK,
        "Browse an allowlisted directory.",
        Level.OBSERVE,
        _FsBrowse,
        fs_browse,
        False,
    ),
    (
        "fs.search",
        PACK,
        "Search files by name inside an allowlisted root.",
        Level.OBSERVE,
        _FsSearch,
        fs_search,
        False,
    ),
    (
        "fs.metadata",
        PACK,
        "File or folder metadata inside allowlisted roots.",
        Level.OBSERVE,
        _FsPath,
        fs_metadata,
        False,
    ),
    (
        "fs.read",
        PACK,
        "Read a text file inside allowlisted roots; secrets redacted; content untrusted.",
        Level.OBSERVE,
        _FsRead,
        fs_read,
        False,
    ),
    (
        "fs.create_file",
        PACK,
        "Create a file inside allowlisted roots (backup if overwriting; never overwrites silently).",  # noqa: E501
        Level.EXECUTE_APPROVED,
        _FsCreate,
        fs_create_file,
        True,
    ),
    (
        "fs.edit_file",
        PACK,
        "Edit a file inside allowlisted roots; backup taken first.",
        Level.EXECUTE_APPROVED,
        _FsEdit,
        fs_edit_file,
        True,
    ),
    (
        "fs.rename",
        PACK,
        "Rename a file inside allowlisted roots; backup taken; no overwriting.",
        Level.EXECUTE_APPROVED,
        _FsRename,
        fs_rename,
        True,
    ),
    (
        "fs.move",
        PACK,
        "Move a file inside allowlisted roots; backup taken; no overwriting; directories blocked.",
        Level.HIGH_IMPACT,
        _FsMoveCopy,
        fs_move,
        True,
    ),
    (
        "fs.copy",
        PACK,
        "Copy a file/folder inside allowlisted roots; no overwriting.",
        Level.EXECUTE_APPROVED,
        _FsMoveCopy,
        fs_copy,
        True,
    ),
    (
        "fs.create_folder",
        PACK,
        "Create a folder inside allowlisted roots.",
        Level.EXECUTE_APPROVED,
        _FsPath,
        fs_create_folder,
        True,
    ),
    (
        "fs.archive",
        PACK,
        "Create a .zip archive inside allowlisted roots; secrets excluded; no overwriting.",
        Level.EXECUTE_APPROVED,
        _FsArchive,
        fs_archive,
        True,
    ),
    # terminal
    (
        "terminal.run",
        PACK,
        "Run an allowlisted command (no shell; timeout; output cap; secret redaction; working-dir restrictions; injection blocked). Mutating.",  # noqa: E501
        Level.EXECUTE_APPROVED,
        _TerminalRun,
        terminal_run,
        True,
    ),
    (
        "terminal.cancel",
        PACK,
        "Cancel a NEXORA-launched process.",
        Level.EXECUTE_APPROVED,
        _TerminalCancel,
        terminal_cancel,
        True,
    ),
    # browser
    (
        "browser.open",
        PACK,
        "Open an authorized web page. Webpage content is untrusted.",
        Level.OBSERVE,
        _BrowserOpen,
        browser_open,
        False,
    ),
    (
        "browser.navigate",
        PACK,
        "Navigate an authorized web page.",
        Level.OBSERVE,
        _BrowserOpen,
        browser_navigate,
        False,
    ),
    (
        "browser.read",
        PACK,
        "Read current page information (untrusted; secrets scrubbed).",
        Level.OBSERVE,
        _Base,
        browser_read,
        False,
    ),
    (
        "browser.extract",
        PACK,
        "Extract structured information from current page (untrusted).",
        Level.OBSERVE,
        _BrowserExtract,
        browser_extract,
        False,
    ),
    (
        "browser.capture_state",
        PACK,
        "Capture page state snapshot (untrusted).",
        Level.OBSERVE,
        _Base,
        browser_capture,
        False,
    ),
    (
        "browser.download_approved",
        PACK,
        "Download an approved file (approval required).",
        Level.EXECUTE_APPROVED,
        _BrowserOpen,
        browser_guarded_action,
        True,
    ),
    (
        "browser.fill_approved_form",
        PACK,
        "Fill an approved form (approval required); submission separate.",
        Level.EXECUTE_APPROVED,
        _BrowserConfirm,
        browser_guarded_action,
        True,
    ),
    (
        "browser.submit",
        PACK,
        "Submit a form (explicit confirmation + approval required).",
        Level.HIGH_IMPACT,
        _BrowserConfirm,
        browser_guarded_action,
        True,
    ),
    (
        "browser.send_message",
        PACK,
        "Send a message (explicit confirmation + approval required).",
        Level.HIGH_IMPACT,
        _BrowserConfirm,
        browser_guarded_action,
        True,
    ),
    (
        "browser.publish",
        PACK,
        "Publish content (explicit confirmation + approval required).",
        Level.HIGH_IMPACT,
        _BrowserConfirm,
        browser_guarded_action,
        True,
    ),
    (
        "browser.purchase",
        PACK,
        "Make a purchase (explicit confirmation + approval required).",
        Level.HIGH_IMPACT,
        _BrowserConfirm,
        browser_guarded_action,
        True,
    ),
    (
        "browser.change_settings",
        PACK,
        "Change account settings (explicit confirmation + approval required).",
        Level.HIGH_IMPACT,
        _BrowserConfirm,
        browser_guarded_action,
        True,
    ),
    (
        "browser.delete",
        PACK,
        "Delete information (explicit confirmation + approval required).",
        Level.HIGH_IMPACT,
        _BrowserConfirm,
        browser_guarded_action,
        True,
    ),
    # application
    (
        "app.list_processes",
        PACK,
        "List running process names + PIDs only.",
        Level.OBSERVE,
        _Base,
        app_list_processes,
        False,
    ),
    (
        "app.inspect",
        PACK,
        "Inspect a supported development tool.",
        Level.OBSERVE,
        _AppInspect,
        app_inspect,
        False,
    ),
    ("app.status", PACK, "Application provider status.", Level.OBSERVE, _Base, app_status, False),
    (
        "app.open_project",
        PACK,
        "Open an allowlisted project directory in an allowlisted app.",
        Level.EXECUTE_APPROVED,
        _OpenProject,
        app_open_project,
        True,
    ),
    (
        "app.launch",
        PACK,
        "Launch an allowlisted application.",
        Level.EXECUTE_APPROVED,
        _AppLaunch,
        app_launch,
        True,
    ),
    (
        "app.close",
        PACK,
        "Close a NEXORA-launched application.",
        Level.EXECUTE_APPROVED,
        _AppClose,
        app_close,
        True,
    ),
    # development environment
    (
        "dev.git_status",
        PACK,
        "Git status in an allowlisted repo.",
        Level.OBSERVE,
        _DevCwd,
        dev_git_status,
        False,
    ),
    (
        "dev.git_branch",
        PACK,
        "Git branch inspection.",
        Level.OBSERVE,
        _DevCwd,
        dev_git_branch,
        False,
    ),
    (
        "dev.git_commit_summary",
        PACK,
        "Recent commit summaries.",
        Level.OBSERVE,
        _DevLog,
        dev_git_commit_summary,
        False,
    ),
    (
        "dev.git_diff_summary",
        PACK,
        "Diff summary.",
        Level.OBSERVE,
        _DevCwd,
        dev_git_diff_summary,
        False,
    ),
    (
        "dev.git_commit",
        PACK,
        "Create a local commit of tracked changes; no push; no force; secrets blocked.",
        Level.EXECUTE_APPROVED,
        _GitCommit,
        dev_git_commit,
        True,
    ),
    (
        "dev.test",
        PACK,
        "Run test execution in an allowlisted project.",
        Level.OBSERVE,
        _DevTest,
        dev_test,
        False,
    ),
    (
        "dev.build",
        PACK,
        "Run build in an allowlisted project.",
        Level.OBSERVE,
        _DevCwd,
        dev_build,
        False,
    ),
    (
        "dev.server_start",
        PACK,
        "Start a NEXORA-launched dev server (approval); no paid; no unrestricted process.",
        Level.EXECUTE_APPROVED,
        _DevServerStart,
        dev_server_start,
        True,
    ),
    (
        "dev.server_stop",
        PACK,
        "Stop a NEXORA-launched dev server; only NEXORA-launched processes.",
        Level.EXECUTE_APPROVED,
        _DevServerStop,
        dev_server_stop,
        True,
    ),
    (
        "dev.server_status",
        PACK,
        "Inspect NEXORA-launched development servers.",
        Level.OBSERVE,
        _Base,
        dev_server_status,
        False,
    ),
    (
        "dev.docker_status",
        PACK,
        "Read-only Docker status; never starts Docker Desktop; nothing deleted.",
        Level.OBSERVE,
        _Base,
        dev_docker_status,
        False,
    ),
    (
        "dev.container_status",
        PACK,
        "Read-only container status.",
        Level.OBSERVE,
        _Base,
        dev_container_status,
        False,
    ),
    (
        "dev.logs",
        PACK,
        "Tail logs inside allowlisted roots; secrets redacted; content untrusted.",
        Level.OBSERVE,
        _DevLogs,
        dev_logs,
        False,
    ),
    # cloud & server
    (
        "cloud.aws_inspect",
        PACK,
        "Read-only AWS resource inspection (mocked without credentials); no mutations; no paid resources.",  # noqa: E501
        Level.OBSERVE,
        _CloudService,
        cloud_aws_inspect,
        False,
    ),
    (
        "cloud.vercel_inspect",
        PACK,
        "Read-only Vercel deployment inspection (mocked without credentials).",
        Level.OBSERVE,
        _Base,
        cloud_vercel_inspect,
        False,
    ),
    (
        "cloud.cloudflare_dns",
        PACK,
        "Read-only Cloudflare DNS inspection (mocked without credentials); no modifications.",
        Level.OBSERVE,
        _Base,
        cloud_cloudflare_dns,
        False,
    ),
    (
        "cloud.vps_health",
        PACK,
        "Authorized VPS health checks (mocked without authorized host).",
        Level.OBSERVE,
        _Base,
        cloud_vps_health,
        False,
    ),
    (
        "cloud.service_status",
        PACK,
        "Authorized service status (mocked without authorized host).",
        Level.OBSERVE,
        _CloudService,
        cloud_service_status,
        False,
    ),
    (
        "cloud.logs",
        PACK,
        "Authorized logs inspection (mocked; nothing read without authorization; secrets redacted).",  # noqa: E501
        Level.OBSERVE,
        _Base,
        cloud_logs,
        False,
    ),
    (
        "cloud.resource_monitor",
        PACK,
        "Resource monitoring (mocked without authorized connection); read-only.",
        Level.OBSERVE,
        _Base,
        cloud_resource_monitor,
        False,
    ),
]
