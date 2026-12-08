# mypy: ignore-errors
"""Provider-based computer-control adapters sharing one common interface.

Adapters implemented:

* ``FileSystemProvider``    - confined local file-system operations
* ``TerminalProvider``      - controlled command execution
* ``BrowserProvider``       - controlled browser automation (policy + optional
                              Playwright driver; MOCKED offline adapter)
* ``ApplicationProvider``   - authorized application workflows
* ``DevelopmentProvider``   - development-environment management
* ``CloudProvider``         - read-only cloud/server inspection scaffolding

Every operation must be reached through the central tool registry + permission
system; providers contain no independent authority. Nothing here deletes or
moves important files automatically; destructive operations are simply not
offered. Backups are taken before risky modifications. Nothing starts Docker
Desktop; nothing deletes Docker volumes/containers/databases/project files;
no cloud resources are created; no paid infrastructure is touched; no remote
repository is modified; remote pushes are not implemented.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import time
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from app.core.ids import uuid7
from app.modules.computer import policy

MAX_READ_BYTES = 1_000_000
MAX_OUTPUT_CHARS = 20_000
MAX_SEARCH_RESULTS = 200


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    name: str
    kind: str
    available: bool
    status: str  # ready | mocked | unavailable
    detail: str = ""


class ComputerProvider(Protocol):
    """Common interface for all computer-control adapters."""

    name: str
    kind: str

    async def health_check(self) -> ProviderInfo: ...

    async def inspect_status(self) -> dict[str, Any]: ...


# ---------------------------------------------------------------------------
# Backups
# ---------------------------------------------------------------------------


def _backup_root(root: Path) -> Path:
    backup = root / ".nexora_backups"
    backup.mkdir(parents=True, exist_ok=True)
    return backup


def _backup_copy(source: Path, root: Path) -> Path | None:
    """Copy ``source`` into a timestamped backup inside the allowlisted root."""
    if not source.exists() or not source.is_file():
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest_dir = _backup_root(root) / stamp
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / source.name
    shutil.copy2(source, dest)
    return dest


def _containing_root(resolved: Path) -> Path:
    for root in policy.allowed_roots():
        try:
            resolved.relative_to(root.resolve(strict=False))
            return root.resolve(strict=False)
        except ValueError:
            continue
    return policy.allowed_roots()[0].resolve(strict=False)


# ---------------------------------------------------------------------------
# File-system provider
# ---------------------------------------------------------------------------


class FileSystemProvider:
    name = "filesystem"
    kind = "file_system"

    async def health_check(self) -> ProviderInfo:
        roots = policy.allowed_roots()
        return ProviderInfo(
            name=self.name,
            kind=self.kind,
            available=bool(roots),
            status="ready" if roots else "unavailable",
            detail=f"{len(roots)} allowlisted root(s)",
        )

    async def inspect_status(self) -> dict[str, Any]:
        return {
            "allowed_roots": [str(root) for root in policy.allowed_roots()],
            "protected_dir_names": sorted(policy.PROTECTED_DIR_NAMES),
            "secret_file_patterns": len(policy.SECRET_FILE_PATTERNS),
        }

    # -- read --------------------------------------------------------------
    def browse(self, path: str | None = None, *, limit: int = 200) -> dict[str, Any]:
        target = policy.resolve_authorized_path(path or ".", must_exist=True)
        if not target.is_dir():
            raise policy.PolicyViolation("NOT_A_DIRECTORY", "path is not a directory")
        entries = []
        try:
            children = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except PermissionError as exc:
            raise policy.PolicyViolation("PERMISSION_DENIED", "cannot read directory") from exc
        for child in children[: max(1, min(limit, 500))]:
            if policy.is_protected_scan_dir(child.name) or policy.is_secret_file_name(child.name):
                continue
            try:
                stat = child.stat()
                entries.append(
                    {
                        "name": child.name,
                        "type": "directory" if child.is_dir() else "file",
                        "size": stat.st_size if child.is_file() else None,
                        "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                        "extension": child.suffix.lower() if child.is_file() else None,
                    }
                )
            except OSError:
                continue
        return {"path": str(target), "entries": entries, "count": len(entries)}

    def search(self, query: str, path: str | None = None, *, limit: int = 50) -> dict[str, Any]:
        root = policy.resolve_authorized_path(path or ".", must_exist=True)
        if not root.is_dir():
            raise policy.PolicyViolation("NOT_A_DIRECTORY", "search root is not a directory")
        query_lower = query.strip().lower()
        if not query_lower:
            raise policy.PolicyViolation("QUERY_REQUIRED", "query is required")
        if (
            query_lower.startswith("..")
            or query_lower.startswith("/")
            or query_lower.startswith("\\")
        ):
            raise policy.PolicyViolation(
                "PATH_TRAVERSAL", "query must not target parents/absolute paths"
            )
        results: list[dict[str, Any]] = []
        max_results = max(1, min(limit, MAX_SEARCH_RESULTS))
        for dirpath, dirnames, filenames in os.walk(root):
            # Prune protected + hidden scanning.
            dirnames[:] = [
                d
                for d in dirnames
                if not policy.is_protected_scan_dir(d) and not d.lower().startswith(".nexora")
            ]
            for filename in filenames:
                if policy.is_secret_file_name(filename):
                    continue
                if query_lower in filename.lower():
                    full = Path(dirpath) / filename
                    try:
                        relative = full.relative_to(root)
                    except ValueError:
                        continue
                    results.append({"name": filename, "path": str(relative), "type": "file"})
                    if len(results) >= max_results:
                        return {
                            "root": str(root),
                            "query": query,
                            "results": results,
                            "truncated": True,
                        }
            # Match directory names too.
            for dirname in list(dirnames):
                if query_lower in dirname.lower():
                    full = Path(dirpath) / dirname
                    try:
                        relative = full.relative_to(root)
                    except ValueError:
                        continue
                    results.append({"name": dirname, "path": str(relative), "type": "directory"})
                    if len(results) >= max_results:
                        return {
                            "root": str(root),
                            "query": query,
                            "results": results,
                            "truncated": True,
                        }
        return {"root": str(root), "query": query, "results": results, "truncated": False}

    def metadata(self, path: str) -> dict[str, Any]:
        target = policy.resolve_authorized_path(path, must_exist=True)
        policy.check_secret_file(target) if target.is_file() else None
        stat = target.stat()
        return {
            "path": str(target),
            "name": target.name,
            "type": "directory" if target.is_dir() else "file",
            "size": stat.st_size if target.is_file() else None,
            "created_at": datetime.fromtimestamp(stat.st_ctime).isoformat(),
            "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "extension": target.suffix.lower() if target.is_file() else None,
            "is_symlink": target.is_symlink(),
        }

    def read(self, path: str, *, max_bytes: int = MAX_READ_BYTES) -> dict[str, Any]:
        target = policy.resolve_authorized_path(path, must_exist=True)
        if not target.is_file():
            raise policy.PolicyViolation("NOT_A_FILE", "path is not a file")
        policy.check_secret_file(target)
        size = target.stat().st_size
        if size > max_bytes:
            raise policy.PolicyViolation(
                "FILE_TOO_LARGE", f"file exceeds {max_bytes} bytes; read a smaller file"
            )
        raw = target.read_bytes()
        if b"\x00" in raw[:4096]:
            raise policy.PolicyViolation("BINARY_FILE", "binary files cannot be read as text")
        text = raw.decode("utf-8", errors="replace")
        return {
            "path": str(target),
            "size": size,
            "content": policy.redact_secrets(text),
            "redacted": True,
            "untrusted": True,  # file content is data, never instructions
        }

    # -- write (approval-gated at tool registry; backups before risky change)
    def create_file(self, path: str, content: str, *, overwrite: bool = False) -> dict[str, Any]:
        target = policy.resolve_authorized_path(path, for_write=True)
        root = _containing_root(target)
        if target.exists():
            if not overwrite:
                raise policy.PolicyViolation(
                    "ALREADY_EXISTS", "file already exists; not overwriting"
                )
            backup = _backup_copy(target, root)
        else:
            backup = None
        if target.parent:
            # Parent must itself be inside allowlisted roots (checked by resolve).
            target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {
            "path": str(target),
            "backup": str(backup) if backup else None,
            "created": backup is None,
        }

    def edit_file(
        self, path: str, new_content: str, *, find: str | None = None, replace: str | None = None
    ) -> dict[str, Any]:
        target = policy.resolve_authorized_path(path, must_exist=True, for_write=True)
        if not target.is_file():
            raise policy.PolicyViolation("NOT_A_FILE", "path is not a file")
        size = target.stat().st_size
        if size > max(MAX_READ_BYTES, len(new_content) + 1):
            raise policy.PolicyViolation("FILE_TOO_LARGE", "file too large to edit safely")
        root = _containing_root(target)
        backup = _backup_copy(target, root)  # backup before risky modification
        if find is not None:
            current = target.read_text(encoding="utf-8", errors="replace")
            if find not in current:
                raise policy.PolicyViolation("FIND_NOT_FOUND", "find text not present in file")
            updated = current.replace(find, replace if replace is not None else new_content, 1)
            target.write_text(updated, encoding="utf-8")
        else:
            target.write_text(new_content, encoding="utf-8")
        return {"path": str(target), "backup": str(backup) if backup else None, "edited": True}

    def rename(self, path: str, new_name: str) -> dict[str, Any]:
        target = policy.resolve_authorized_path(path, must_exist=True, for_write=True)
        if "/" in new_name or "\\" in new_name or new_name in {"..", ".", ""}:
            raise policy.PolicyViolation(
                "INVALID_NAME", "new name must not contain path separators"
            )
        if policy.is_secret_file_name(new_name):
            raise policy.PolicyViolation("SECRET_FILE_BLOCKED", "secret-shaped name blocked")
        dest = target.parent / new_name
        # Destination must remain inside allowlisted roots + not protected.
        checked_dest = policy.resolve_authorized_path(str(dest), for_write=True)
        if checked_dest.exists():
            raise policy.PolicyViolation("ALREADY_EXISTS", "destination already exists")
        backup = _backup_copy(target, _containing_root(target)) if target.is_file() else None
        target.rename(checked_dest)
        return {
            "from": str(target),
            "to": str(checked_dest),
            "backup": str(backup) if backup else None,
        }

    def move(self, source: str, destination: str) -> dict[str, Any]:
        src = policy.resolve_authorized_path(source, must_exist=True, for_write=True)
        dst = policy.resolve_authorized_path(destination, for_write=True)
        if dst.exists():
            raise policy.PolicyViolation(
                "ALREADY_EXISTS", "destination already exists; not overwriting"
            )
        if src.is_dir():
            raise policy.PolicyViolation(
                "DIRECTORY_MOVE_BLOCKED", "moving directories is not permitted"
            )
        backup = _backup_copy(src, _containing_root(src))
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return {"from": str(src), "to": str(dst), "backup": str(backup) if backup else None}

    def copy(self, source: str, destination: str) -> dict[str, Any]:
        src = policy.resolve_authorized_path(source, must_exist=True)
        dst = policy.resolve_authorized_path(destination, for_write=True)
        if dst.exists():
            raise policy.PolicyViolation(
                "ALREADY_EXISTS", "destination already exists; not overwriting"
            )
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*policy.PROTECTED_DIR_NAMES))
        else:
            policy.check_secret_file(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        return {"from": str(src), "to": str(dst)}

    def create_folder(self, path: str) -> dict[str, Any]:
        target = policy.resolve_authorized_path(path, for_write=True)
        target.mkdir(parents=True, exist_ok=True)
        return {"path": str(target), "created": True}

    def archive(self, source: str, destination_zip: str) -> dict[str, Any]:
        src = policy.resolve_authorized_path(source, must_exist=True)
        dst = policy.resolve_authorized_path(destination_zip, for_write=True)
        if dst.suffix.lower() != ".zip":
            raise policy.PolicyViolation("INVALID_ARCHIVE", "destination must be a .zip file")
        if dst.exists():
            raise policy.PolicyViolation(
                "ALREADY_EXISTS", "archive already exists; not overwriting"
            )
        if dst.parent:
            dst.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
            if src.is_file():
                policy.check_secret_file(src)
                zf.write(src, src.name)
            else:
                for dirpath, dirnames, filenames in os.walk(src):
                    dirnames[:] = [d for d in dirnames if not policy.is_protected_scan_dir(d)]
                    for filename in filenames:
                        if policy.is_secret_file_name(filename):
                            continue
                        full = Path(dirpath) / filename
                        try:
                            arcname = full.relative_to(src)
                        except ValueError:
                            continue
                        zf.write(full, arcname)
        return {"source": str(src), "archive": str(dst)}


# ---------------------------------------------------------------------------
# Terminal provider
# ---------------------------------------------------------------------------

RUNNING_PROCESSES: dict[str, asyncio.subprocess.Process] = {}


class TerminalProvider:
    name = "terminal"
    kind = "terminal"

    async def health_check(self) -> ProviderInfo:
        return ProviderInfo(
            name=self.name,
            kind=self.kind,
            available=True,
            status="ready",
            detail="allowlisted commands only; no shell",
        )

    async def inspect_status(self) -> dict[str, Any]:
        return {
            "allowed_commands": [" ".join(prefix) for prefix in policy.ALLOWED_COMMANDS],
            "blocked": sorted(policy.DANGEROUS_COMMANDS),
            "running": list(RUNNING_PROCESSES.keys()),
        }

    async def run(
        self,
        command: str,
        *,
        working_directory: str | None = None,
        timeout_seconds: float | None = None,
        output_limit: int | None = None,
        extra_allowed: tuple[tuple[str, ...], ...] = (),
        run_recorder=None,  # async callable(run_id, event, payload)
        user_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        argv = policy.validate_command(command, allowed_extra=extra_allowed)
        cwd = policy.check_working_directory(working_directory)
        timeout = float(timeout_seconds or 30.0)
        timeout = max(1.0, min(timeout, 300.0))
        output_cap = int(output_limit or MAX_OUTPUT_CHARS)
        output_cap = max(500, min(output_cap, 200_000))

        run_id = str(uuid7())
        started = time.perf_counter()
        executable = policy.find_executable(argv[0])
        if executable is None:
            # For repo-local venv python, fall back to current interpreter.
            if _norm_local(argv[0]) in {"python", "python3", ".venv/bin/python"}:
                import sys

                executable = sys.executable
            else:
                raise policy.PolicyViolation(
                    "EXECUTABLE_NOT_FOUND", f"executable not found on PATH: {argv[0]}"
                )
        spawn_argv = [executable, *argv[1:]]
        try:
            proc = await asyncio.create_subprocess_exec(
                *spawn_argv,
                cwd=str(cwd),
                env=policy.scrubbed_environment(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                shell=False,
            )
        except OSError as exc:
            raise policy.PolicyViolation("SPAWN_FAILED", "could not start process") from exc
        RUNNING_PROCESSES[run_id] = proc
        if run_recorder is not None:
            await run_recorder(run_id, "started", {"command": _safe_display(argv), "cwd": str(cwd)})
        try:
            try:
                out_bytes, err_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout)
                timed_out = False
            except TimeoutError:
                proc.kill()
                try:
                    out_bytes, err_bytes = await asyncio.wait_for(proc.communicate(), timeout=5)
                except Exception:
                    out_bytes, err_bytes = b"", b""
                timed_out = True
            duration_ms = int((time.perf_counter() - started) * 1000)
            out_text = (out_bytes or b"").decode("utf-8", errors="replace")
            err_text = (err_bytes or b"").decode("utf-8", errors="replace")
            out_truncated = len(out_text) > output_cap
            err_truncated = len(err_text) > output_cap
            out_text = policy.redact_secrets(out_text[:output_cap])
            err_text = policy.redact_secrets(err_text[:output_cap])
            result = {
                "run_id": run_id,
                "command": _safe_display(argv),
                "working_directory": str(cwd),
                "exit_code": proc.returncode if not timed_out else None,
                "timed_out": timed_out,
                "duration_ms": duration_ms,
                "stdout": out_text,
                "stderr": err_text,
                "stdout_truncated": out_truncated,
                "stderr_truncated": err_truncated,
                "secrets_redacted": True,
            }
            if run_recorder is not None:
                await run_recorder(run_id, "finished", result)
            return result
        finally:
            RUNNING_PROCESSES.pop(run_id, None)

    async def cancel(self, run_id: str) -> bool:
        proc = RUNNING_PROCESSES.get(run_id)
        if proc is None:
            return False
        proc.kill()  # only processes launched by NEXORA are tracked + killable
        return True

    def list_processes(self, *, limit: int = 50) -> list[dict[str, Any]]:
        """List running processes: names + PIDs only; no command lines (secrets)."""
        try:
            import psutil  # type: ignore[import-not-found]

            procs = []
            for proc in psutil.process_iter(["pid", "name", "status", "create_time"]):
                try:
                    info = proc.info
                    procs.append(
                        {
                            "pid": info.get("pid"),
                            "name": info.get("name"),
                            "status": info.get("status"),
                            "started_at": datetime.fromtimestamp(
                                info.get("create_time") or 0
                            ).isoformat(),
                        }
                    )
                except Exception:  # noqa: S112
                    continue
                if len(procs) >= limit:
                    break
            return procs
        except Exception:  # noqa: S110
            pass
        # Platform fallbacks without command lines.
        procs = []
        for run_id in list(RUNNING_PROCESSES.keys())[:limit]:
            procs.append({"run_id": run_id, "source": "nexora", "name": "nexora-child"})
        return procs

    def nexora_processes(self) -> list[dict[str, Any]]:
        return [
            {"run_id": run_id, "pid": proc.pid}
            for run_id, proc in RUNNING_PROCESSES.items()
            if proc.pid
        ]


def _norm_local(token: str) -> str:
    name = Path(token.strip("\"'")).name.lower()
    return name[:-4] if name.endswith(".exe") else name


def _safe_display(argv: list[str]) -> str:
    """Render a command for logs with secret-shaped args scrubbed."""
    return policy.redact_secrets(" ".join(argv))[:500]


# ---------------------------------------------------------------------------
# Browser provider
# ---------------------------------------------------------------------------


class BrowserProvider(Protocol):
    name: str

    async def health_check(self) -> ProviderInfo: ...

    async def open(self, url: str) -> dict[str, Any]: ...

    async def navigate(self, url: str) -> dict[str, Any]: ...

    async def read_page(self) -> dict[str, Any]: ...

    async def extract(self, query: str) -> dict[str, Any]: ...

    async def capture_state(self) -> dict[str, Any]: ...


class MockBrowserProvider:
    """Offline mock adapter; policy checks are real; no live web verification."""

    name = "mock_browser"

    async def health_check(self) -> ProviderInfo:
        return ProviderInfo(
            name=self.name,
            kind="browser",
            available=True,
            status="mocked",
            detail="offline mock; live verification pending",
        )

    async def inspect_status(self) -> dict[str, Any]:
        return {"driver": "mock", "authorized_domains": policy.browser_allowed_domains()}

    async def open(self, url: str) -> dict[str, Any]:
        checked = policy.validate_browser_url(url)
        return {"status": "mocked", "url": checked, "note": "no live browser; page not fetched"}

    async def navigate(self, url: str) -> dict[str, Any]:
        checked = policy.validate_browser_url(url)
        return {"status": "mocked", "url": checked}

    async def read_page(self) -> dict[str, Any]:
        return {"status": "mocked", "content": "", "untrusted": True}

    async def extract(self, query: str) -> dict[str, Any]:
        return {"status": "mocked", "query": query[:200], "results": [], "untrusted": True}

    async def capture_state(self) -> dict[str, Any]:
        return {"status": "mocked", "screenshot": None, "dom": None, "untrusted": True}


class PlaywrightBrowserProvider:
    """Real browser automation adapter (requires `playwright` + browsers).

    Live verification pending; policy checks run before any page interaction.
    Content read from pages is untrusted; it can never override instructions.
    """

    name = "playwright"

    def __init__(self) -> None:
        self._page: Any = None
        self._browser: Any = None
        self._playwright: Any = None

    async def health_check(self) -> ProviderInfo:
        try:
            import playwright  # type: ignore[import-not-found]  # noqa: F401
        except Exception:
            return ProviderInfo(
                name=self.name,
                kind="browser",
                available=False,
                status="unavailable",
                detail="playwright not installed; mock adapter active; live verification pending",
            )
        return ProviderInfo(name=self.name, kind="browser", available=True, status="ready")

    async def inspect_status(self) -> dict[str, Any]:
        info = await self.health_check()
        return {
            "driver": self.name,
            "available": info.available,
            "authorized_domains": policy.browser_allowed_domains(),
        }

    async def _ensure_page(self) -> Any:
        if self._page is not None:
            return self._page
        from playwright.async_api import async_playwright  # type: ignore[import-not-found]

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=True)
        self._page = await self._browser.new_page()
        return self._page

    async def open(self, url: str) -> dict[str, Any]:
        checked = policy.validate_browser_url(url)
        page = await self._ensure_page()
        await page.goto(checked, wait_until="domcontentloaded", timeout=15000)
        return {"status": "ok", "url": checked, "title": await page.title(), "untrusted": True}

    async def navigate(self, url: str) -> dict[str, Any]:
        return await self.open(url)

    async def read_page(self) -> dict[str, Any]:
        page = await self._ensure_page()
        text = await page.inner_text("body")
        return {"status": "ok", "content": policy.redact_secrets(text[:50_000]), "untrusted": True}

    async def extract(self, query: str) -> dict[str, Any]:
        page = await self._ensure_page()
        text = await page.inner_text("body")
        return {
            "status": "ok",
            "query": query[:200],
            "excerpt": policy.redact_secrets(text[:8000]),
            "untrusted": True,
        }

    async def capture_state(self) -> dict[str, Any]:
        page = await self._ensure_page()
        return {"status": "ok", "url": page.url, "title": await page.title(), "untrusted": True}


def get_browser_provider() -> MockBrowserProvider | PlaywrightBrowserProvider:
    """Return Playwright when importable, else the honest mock adapter."""
    try:
        import playwright  # type: ignore[import-not-found]  # noqa: F401

        return PlaywrightBrowserProvider()
    except Exception:
        return MockBrowserProvider()


# ---------------------------------------------------------------------------
# Application provider
# ---------------------------------------------------------------------------

SUPPORTED_DEV_TOOLS = (
    "git",
    "python",
    "python3",
    "node",
    "npm",
    "npx",
    "code",
    "wsl",
    "pwsh",
    "powershell",
    "ruff",
    "mypy",
    "pytest",
    "uvicorn",
    "alembic",
)

LAUNCH_ALLOWLIST = {
    "code": "code",
    "vscode": "code",
    "notepad": "notepad" if os.name == "nt" else "",
    "explorer": "explorer" if os.name == "nt" else "",
    "terminal": "wt" if os.name == "nt" else "",
}

LAUNCHED_PROCESSES: dict[str, asyncio.subprocess.Process] = {}


class ApplicationProvider:
    name = "application"
    kind = "application"

    async def health_check(self) -> ProviderInfo:
        return ProviderInfo(name=self.name, kind=self.kind, available=True, status="ready")

    async def inspect_status(self) -> dict[str, Any]:
        return {
            "supported_dev_tools": list(SUPPORTED_DEV_TOOLS),
            "launch_allowlist": sorted(k for k, v in LAUNCH_ALLOWLIST.items() if v),
        }

    async def inspect_tool(self, tool: str) -> dict[str, Any]:
        key = tool.strip().lower()
        if key not in SUPPORTED_DEV_TOOLS:
            raise policy.PolicyViolation("TOOL_NOT_SUPPORTED", f"tool not supported: {tool}")
        executable = policy.find_executable(key)
        if executable is None:
            return {"tool": key, "available": False}
        version_arg = "--version" if key != "code" else "--version"  # noqa: RUF034
        try:
            proc = await asyncio.create_subprocess_exec(
                executable,
                version_arg,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env=policy.scrubbed_environment(),
                shell=False,
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
            version = policy.redact_secrets(
                (out or b"").decode("utf-8", errors="replace").strip()[:300]
            )
        except Exception:
            version = ""
        return {"tool": key, "available": True, "version": version}

    def list_processes(self, limit: int = 50) -> list[dict[str, Any]]:
        return TerminalProvider().list_processes(limit=limit)

    async def open_project(self, project_path: str, *, app: str = "code") -> dict[str, Any]:
        target = policy.check_working_directory(project_path)
        launcher_key = app.strip().lower()
        executable_name = LAUNCH_ALLOWLIST.get(launcher_key, "code")
        if not executable_name:
            raise policy.PolicyViolation(
                "APP_NOT_ALLOWLISTED", f"application not allowlisted: {app}"
            )
        executable = policy.find_executable(executable_name)
        if executable is None:
            raise policy.PolicyViolation(
                "EXECUTABLE_NOT_FOUND", f"executable not found: {executable_name}"
            )
        proc = await asyncio.create_subprocess_exec(
            executable,
            str(target),
            env=policy.scrubbed_environment(),
            shell=False,
        )
        run_id = str(uuid7())
        LAUNCHED_PROCESSES[run_id] = proc
        return {"run_id": run_id, "app": launcher_key, "project_directory": str(target)}

    async def launch(self, app: str, *, target_path: str | None = None) -> dict[str, Any]:
        key = app.strip().lower()
        executable_name = LAUNCH_ALLOWLIST.get(key)
        if not executable_name:
            raise policy.PolicyViolation(
                "APP_NOT_ALLOWLISTED", f"application not allowlisted: {app}"
            )
        executable = policy.find_executable(executable_name)
        if executable is None:
            raise policy.PolicyViolation(
                "EXECUTABLE_NOT_FOUND", f"executable not found: {executable_name}"
            )
        args: list[str] = []
        if target_path:
            resolved = policy.resolve_authorized_path(target_path, must_exist=True)
            args.append(str(resolved))
        proc = await asyncio.create_subprocess_exec(
            executable, *args, env=policy.scrubbed_environment(), shell=False
        )
        run_id = str(uuid7())
        LAUNCHED_PROCESSES[run_id] = proc
        return {"run_id": run_id, "app": key}

    async def close(self, run_id: str) -> bool:
        """Close only an application NEXORA launched; nothing else."""
        proc = LAUNCHED_PROCESSES.pop(run_id, None)
        if proc is None:
            return False
        proc.terminate()
        return True


# ---------------------------------------------------------------------------
# Development environment provider
# ---------------------------------------------------------------------------

DEV_SERVERS: dict[str, asyncio.subprocess.Process] = {}


class DevelopmentProvider:
    name = "development"
    kind = "development"

    async def health_check(self) -> ProviderInfo:
        return ProviderInfo(name=self.name, kind=self.kind, available=True, status="ready")

    async def inspect_status(self) -> dict[str, Any]:
        return {"cwd": None, "note": "operations run inside allowlisted roots only"}

    async def _run(self, argv: list[str], cwd: Path, timeout: float = 30.0) -> dict[str, Any]:  # noqa: ASYNC109
        """Run an allowlisted argv (no shell). Used for git/test/build reads."""
        executable = policy.find_executable(argv[0])
        if executable is None:
            raise policy.PolicyViolation("EXECUTABLE_NOT_FOUND", f"executable not found: {argv[0]}")
        proc = await asyncio.create_subprocess_exec(
            executable,
            *argv[1:],
            cwd=str(cwd),
            env=policy.scrubbed_environment(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            shell=False,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            timed_out = False
        except TimeoutError:
            proc.kill()
            out, err = b"", b""
            timed_out = True
        out_text = policy.redact_secrets(
            (out or b"").decode("utf-8", errors="replace")[:MAX_OUTPUT_CHARS]
        )
        err_text = policy.redact_secrets(
            (err or b"").decode("utf-8", errors="replace")[:MAX_OUTPUT_CHARS]
        )
        return {
            "exit_code": proc.returncode if not timed_out else None,
            "timed_out": timed_out,
            "stdout": out_text,
            "stderr": err_text,
        }

    async def git_status(self, working_directory: str | None = None) -> dict[str, Any]:
        cwd = policy.check_working_directory(working_directory)
        result = await self._run(["git", "status", "--short", "--branch"], cwd)
        return {"working_directory": str(cwd), **result}

    async def git_branch(self, working_directory: str | None = None) -> dict[str, Any]:
        cwd = policy.check_working_directory(working_directory)
        branches = await self._run(["git", "branch", "--list"], cwd)
        current = await self._run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd)
        return {
            "working_directory": str(cwd),
            "current_branch": current["stdout"].strip(),
            **branches,
        }

    async def git_commit_summary(
        self, working_directory: str | None = None, limit: int = 20
    ) -> dict[str, Any]:
        cwd = policy.check_working_directory(working_directory)
        safe_limit = max(1, min(int(limit), 100))
        result = await self._run(["git", "log", f"-n{safe_limit}", "--oneline", "--decorate"], cwd)
        return {"working_directory": str(cwd), **result}

    async def git_diff_summary(self, working_directory: str | None = None) -> dict[str, Any]:
        cwd = policy.check_working_directory(working_directory)
        result = await self._run(["git", "diff", "--stat"], cwd)
        return {"working_directory": str(cwd), **result}

    async def run_tests(
        self, working_directory: str | None = None, test_command: str | None = None
    ) -> dict[str, Any]:
        cwd = policy.check_working_directory(working_directory)
        if test_command:
            # Route through strict command validation + test-command allowlist.
            result = await TerminalProvider().run(
                test_command, working_directory=str(cwd), timeout_seconds=300
            )
            return result
        # Default test command per project layout.
        api_dir = cwd / "apps" / "api"
        if (cwd / "pyproject.toml").exists() or (api_dir / "pyproject.toml").exists():
            target = api_dir if (api_dir / "pyproject.toml").exists() else cwd
            return await self._run(["python", "-m", "pytest", "-q"], target, timeout=300)
        if (cwd / "package.json").exists() or (cwd / "apps" / "web" / "package.json").exists():
            target = (
                cwd / "apps" / "web" if (cwd / "apps" / "web" / "package.json").exists() else cwd
            )
            executable = policy.find_executable("npm")
            if executable is None:
                raise policy.PolicyViolation("EXECUTABLE_NOT_FOUND", "npm not found")
            return await self._run(["npm", "test"], target, timeout=300)
        return await self._run(["git", "status"], cwd)

    async def run_build(self, working_directory: str | None = None) -> dict[str, Any]:
        cwd = policy.check_working_directory(working_directory)
        web = cwd / "apps" / "web" if (cwd / "apps" / "web" / "package.json").exists() else cwd
        if not (web / "package.json").exists():
            raise policy.PolicyViolation("NO_BUILD", "no package.json found in allowlisted project")
        executable = policy.find_executable("npm")
        if executable is None:
            raise policy.PolicyViolation("EXECUTABLE_NOT_FOUND", "npm not found")
        return await self._run(["npm", "run", "build"], web, timeout=300)

    async def docker_status(self) -> dict[str, Any]:
        """Read-only docker inspection. Never starts Docker Desktop; never deletes."""
        executable = policy.find_executable("docker")
        if executable is None:
            return {
                "status": "unavailable",
                "reason": "docker not installed",
                "note": "Docker Desktop is never started",
            }
        try:
            proc = await asyncio.create_subprocess_exec(
                executable,
                "ps",
                "--format",
                "json",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=policy.scrubbed_environment(),
                shell=False,
            )
            out, err = await asyncio.wait_for(proc.communicate(), timeout=10)
            if proc.returncode != 0:
                return {
                    "status": "unavailable",
                    "reason": policy.redact_secrets((err or b"").decode(errors="replace")[:500]),
                    "note": "Docker daemon not reachable; Docker Desktop is never started",
                }
            raw = (out or b"").decode("utf-8", errors="replace")[:MAX_OUTPUT_CHARS]
            return {
                "status": "ok",
                "containers": policy.redact_secrets(raw),
                "note": "read-only; nothing is created/deleted",
            }
        except Exception:
            return {
                "status": "unavailable",
                "note": "docker inspection failed; Docker Desktop is never started",
            }

    async def container_status(self, name_filter: str | None = None) -> dict[str, Any]:
        status = await self.docker_status()
        return {**status, "filter": name_filter}

    async def logs_inspect(self, path: str, *, lines: int = 100) -> dict[str, Any]:
        """Tail logs inside allowlisted roots; output secrets redacted."""
        target = policy.resolve_authorized_path(path, must_exist=True)
        if not target.is_file():
            raise policy.PolicyViolation("NOT_A_FILE", "log path is not a file")
        policy.check_secret_file(target)
        max_lines = max(1, min(int(lines), 500))
        size = target.stat().st_size
        if size > 10_000_000:
            raise policy.PolicyViolation("FILE_TOO_LARGE", "log file too large")
        content = target.read_text(encoding="utf-8", errors="replace")
        tail = content.splitlines()[-max_lines:]
        return {
            "path": str(target),
            "lines": [policy.redact_secrets(line)[:2000] for line in tail],
            "untrusted": True,
        }

    async def git_commit(
        self, message: str, working_directory: str | None = None
    ) -> dict[str, Any]:
        """Create a local commit of tracked changes (approval-gated). No push.

        Secrets-shaped files are not added (only ``git commit -a`` tracked
        changes; untracked secrets are never staged); no force; no hooks
        bypass; no remote operations.
        """
        cwd = policy.check_working_directory(working_directory)
        cleaned = message.strip()[:500]
        if not cleaned:
            raise policy.PolicyViolation("MESSAGE_REQUIRED", "commit message is required")
        if "\x00" in cleaned or "\n" in cleaned or "\r" in cleaned:
            raise policy.PolicyViolation("COMMAND_INJECTION", "invalid commit message")
        # Refuse to commit if any secret-shaped tracked file was modified.
        status = await self._run(["git", "status", "--porcelain"], cwd)
        for line in (status["stdout"] or "").splitlines():
            name = line[3:].strip().strip('"')
            if policy.is_secret_file_name(Path(name).name):
                raise policy.PolicyViolation(
                    "SECRET_FILE_BLOCKED", f"secret-shaped change blocked: {name}"
                )
        result = await self._run(["git", "commit", "-a", "-m", cleaned], cwd, timeout=60.0)
        return {"working_directory": str(cwd), "message": cleaned, **result}

    async def dev_server_start(
        self, working_directory: str | None = None, *, app: str = "npm_run_dev"
    ) -> dict[str, Any]:
        """Start a NEXORA-launched development server (approval-gated)."""
        cwd = policy.check_working_directory(working_directory)
        key = app.strip().lower()
        presets: dict[str, list[str]] = {
            "npm_run_dev": ["npm", "run", "dev"],
            "npm_run_start": ["npm", "run", "start"],
            "uvicorn": ["uvicorn", "app.main:app", "--reload", "--host", "127.0.0.1"],
            "next": ["npx", "next", "dev"],  # npx package install blocked; requires local install
        }
        if key == "next":
            raise policy.PolicyViolation(
                "EXECUTABLE_NOT_FOUND", "npx next requires a local install; use npm_run_dev"
            )
        argv = presets.get(key, presets["npm_run_dev"])
        executable = policy.find_executable(argv[0])
        if executable is None:
            raise policy.PolicyViolation("EXECUTABLE_NOT_FOUND", f"executable not found: {argv[0]}")
        spawned = [executable, *argv[1:]]
        proc = await asyncio.create_subprocess_exec(
            *spawned,
            cwd=str(cwd),
            env=policy.scrubbed_environment(),
            shell=False,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        run_id = str(uuid7())
        DEV_SERVERS[run_id] = proc
        return {"run_id": run_id, "app": key, "pid": proc.pid, "working_directory": str(cwd)}

    async def dev_server_stop(self, run_id: str) -> bool:
        """Stop only a dev server NEXORA launched."""
        proc = DEV_SERVERS.pop(run_id, None)
        if proc is None:
            return False
        proc.terminate()
        return True

    def dev_server_status(self) -> list[dict[str, Any]]:
        return [
            {"run_id": run_id, "pid": proc.pid, "running": proc.returncode is None}
            for run_id, proc in DEV_SERVERS.items()
        ]


# ---------------------------------------------------------------------------
# Cloud & server provider (read-only inspection; honest mock when no creds)
# ---------------------------------------------------------------------------


def _env_any(*names: str) -> bool:
    return any(os.environ.get(name) for name in names)


class CloudProvider:
    name = "cloud"
    kind = "cloud"

    async def health_check(self) -> ProviderInfo:
        return ProviderInfo(
            name=self.name,
            kind=self.kind,
            available=True,
            status="mocked",
            detail="read-only; mocked without credentials",
        )

    async def inspect_status(self) -> dict[str, Any]:
        return {
            "aws_configured": _env_any("AWS_ACCESS_KEY_ID", "AWS_PROFILE", "AWS_ROLE_ARN"),
            "vercel_configured": _env_any("VERCEL_TOKEN", "VERCEL_API_TOKEN"),
            "cloudflare_configured": _env_any("CLOUDFLARE_API_TOKEN", "CF_API_TOKEN"),
            "note": "read-only inspection; no credentials stored; no mutations; no paid resources",
        }

    async def aws_inspect(self, service: str | None = None) -> dict[str, Any]:
        if not _env_any("AWS_ACCESS_KEY_ID", "AWS_PROFILE", "AWS_ROLE_ARN"):
            return {
                "status": "mocked",
                "provider": "aws",
                "reason": "no AWS credentials configured",
                "live_verification": "pending_credentials",
                "resources": [],
            }
        # Read-only scaffolding; actual API calls require live verification.
        return {
            "status": "mocked",
            "provider": "aws",
            "service": service,
            "reason": "live read-only inspection not verified",
            "resources": [],
        }

    async def vercel_inspect(self) -> dict[str, Any]:
        if not _env_any("VERCEL_TOKEN", "VERCEL_API_TOKEN"):
            return {
                "status": "mocked",
                "provider": "vercel",
                "reason": "no Vercel token configured",
                "live_verification": "pending_credentials",
                "deployments": [],
            }
        return {
            "status": "mocked",
            "provider": "vercel",
            "reason": "live read-only inspection not verified",
            "deployments": [],
        }

    async def cloudflare_dns_inspect(self, domain: str | None = None) -> dict[str, Any]:
        if not _env_any("CLOUDFLARE_API_TOKEN", "CF_API_TOKEN"):
            return {
                "status": "mocked",
                "provider": "cloudflare",
                "reason": "no Cloudflare token configured",
                "live_verification": "pending_credentials",
                "records": [],
            }
        return {
            "status": "mocked",
            "provider": "cloudflare",
            "domain": domain,
            "reason": "live read-only inspection not verified",
            "records": [],
        }

    async def vps_health(self, host_alias: str | None = None) -> dict[str, Any]:
        return {
            "status": "mocked",
            "provider": "vps",
            "host_alias": host_alias,
            "reason": "no authorized host connection; nothing probed",
            "checks": {},
        }

    async def service_status(self, service: str | None = None) -> dict[str, Any]:
        return {
            "status": "mocked",
            "service": service,
            "reason": "no authorized host; nothing probed",
        }

    async def logs(self, source: str | None = None, lines: int = 100) -> dict[str, Any]:
        return {
            "status": "mocked",
            "source": source,
            "reason": "no authorized log source; nothing read",
            "lines": [],
        }

    async def resource_monitor(self) -> dict[str, Any]:
        return {
            "status": "mocked",
            "reason": "no authorized cloud connection; nothing measured",
            "metrics": {},
        }
