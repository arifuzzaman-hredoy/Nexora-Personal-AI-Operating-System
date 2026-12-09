#!/usr/bin/env python3
"""NEXORA Windows Local Agent (Mission 15).

A lightweight, capability-limited executor that runs on the owner's Windows
machine. It never listens on a port: it makes outbound HTTPS requests to the
NEXORA API, claims one authorized task at a time, re-validates it locally,
executes it with native Windows facilities and reports a structured result.

Security posture (mirrors the server-side catalogue):
* Paired device token only (stored in agent_config.json, never committed).
* Unknown capabilities are refused locally, even if the server asked.
* Application launches come from a fixed allowlist (no arbitrary executables).
* File operations are confined to the configured allowed roots; protected
  system directories and .git/.venv/node_modules are always refused.
* Deletions and messaging require a server-side approval before they ever
  reach this agent; the agent additionally refuses destructive recursion.
* Every execution is printed to the local console with its task id.

Run:  python nexora_agent.py --config agent_config.json --once
      python nexora_agent.py --config agent_config.json            (loop)
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

AGENT_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# Capability catalogue (mirrors apps/api/app/modules/computer/agent_policy.py)
# ---------------------------------------------------------------------------

CAPABILITIES = {
    "system.info", "app.open", "app.list", "app.close", "browser.open",
    "fs.list", "fs.search", "fs.read", "fs.mkdir", "fs.copy", "fs.write",
    "fs.rename", "fs.move", "fs.delete", "docker.ps", "git.status",
    "comm.whatsapp_draft", "terminal.run",
    "window.list", "window.focus", "window.minimize", "window.maximize",
    "window.restore", "input.type", "input.keys", "screen.capture",
}

# Processes NEXORA may never focus or type into (system/security critical).
PROTECTED_PROCESSES = {
    "lsass", "winlogon", "csrss", "services", "svchost", "system", "registry",
    "smss", "dwm", "msmpeng", "securityhealthservice", "wininit", "fontdrvhost",
}

KEY_COMBOS = {
    "^a", "^c", "^v", "^s", "^z", "^f", "^w", "^t", "^n",
    "{ENTER}", "{TAB}", "{ESC}", "{BACKSPACE}", "{DELETE}",
    "{UP}", "{DOWN}", "{LEFT}", "{RIGHT}", "{HOME}", "{END}",
    "{PGUP}", "{PGDN}", "^+s", "^+t",
}

MAX_TYPE_CHARS = 2000

APP_ALLOWLIST = {
    "chrome": "chrome", "google chrome": "chrome",
    "edge": "msedge", "microsoft edge": "msedge", "firefox": "firefox",
    "code": "code", "vs code": "code", "vscode": "code", "visual studio code": "code",
    "notepad": "notepad", "whatsapp": "whatsapp", "explorer": "explorer",
    "file explorer": "explorer", "terminal": "wt", "windows terminal": "wt",
    "docker desktop": "docker desktop", "powershell": "powershell",
}

TERMINAL_ALLOWLIST = (
    "git status", "git log", "git diff", "docker ps", "docker images",
    "pytest", "python -m pytest", "npm test", "npm run typecheck",
)

PROTECTED_NAMES = {".git", ".venv", "node_modules", "__pycache__"}
PROTECTED_PREFIXES = (
    r"c:\windows", r"c:\program files", r"c:\program files (x86)",
    r"c:\programdata", r"c:\recovery", r"c:\$recycle.bin",
)
MAX_READ_BYTES = 200_000
MAX_SEARCH_RESULTS = 50
MAX_OUTPUT = 6_000


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def clip(value: Any, limit: int = MAX_OUTPUT) -> str:
    text = value if isinstance(value, str) else str(value)
    return text[:limit] + ("…[truncated]" if len(text) > limit else "")


def run_ps(script: str, timeout: float = 45.0) -> tuple[int, str, str]:
    """Run a PowerShell script through the fixed powershell.exe launcher.

    stdin is detached (DEVNULL): an inherited pipe handle can make PowerShell
    block forever waiting for input after certain UI operations. Timeouts are
    converted into an explicit error instead of crashing the agent.
    """
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("PowerShell operation timed out") from exc
    return completed.returncode, completed.stdout, completed.stderr


def powershell_json(script: str) -> Any:
    code, out, err = run_ps(script.rstrip() + " | ConvertTo-Json -Depth 4 -Compress")
    if code != 0:
        raise RuntimeError(f"PowerShell failed: {clip(err, 400)}")
    out = out.strip()
    return json.loads(out) if out else None


# ---------------------------------------------------------------------------
# Path confinement
# ---------------------------------------------------------------------------


def _normalized(path: Path) -> str:
    return str(path).replace("\\", "/").rstrip("/").lower()


def resolve_confined(raw: str, allowed_roots: list[str]) -> Path:
    if not raw:
        raise PermissionError("Path is required")
    candidate = Path(raw).expanduser().resolve()
    text = _normalized(candidate)
    if any(text == p or text.startswith(p + "/") or text.startswith(p) for p in PROTECTED_PREFIXES):
        raise PermissionError("Protected system location")
    if any(part in PROTECTED_NAMES for part in candidate.parts):
        raise PermissionError("Protected folder (.git/.venv/node_modules)")
    roots = [Path(root).expanduser().resolve() for root in allowed_roots]
    if not roots:
        raise PermissionError("No allowed directories are configured for this agent")
    for root in roots:
        root_text = _normalized(root)
        if text == root_text or text.startswith(root_text + "/"):
            return candidate
    raise PermissionError("Path is outside the agent's allowed directories")


# ---------------------------------------------------------------------------
# Capability implementations (Windows)
# ---------------------------------------------------------------------------


def system_info() -> dict[str, Any]:
    ps = r"""
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$gpu = Get-CimInstance Win32_VideoController | Select-Object -First 3 Name, AdapterRAM
$disks = Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object DeviceID, Size, FreeSpace, VolumeName
[pscustomobject]@{
  computer = $env:COMPUTERNAME
  os = $os.Caption
  os_build = $os.BuildNumber
  arch = $cs.SystemType
  cpu = $cpu.Name
  cpu_cores = $cpu.NumberOfCores
  cpu_threads = $cpu.NumberOfLogicalProcessors
  ram_total_gb = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2)
  ram_free_gb = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
  gpu = @($gpu | ForEach-Object { $_.Name })
  disks = @($disks | ForEach-Object { [pscustomobject]@{ id = $_.DeviceID; total_gb = [math]::Round($_.Size / 1GB, 2); free_gb = [math]::Round($_.FreeSpace / 1GB, 2); label = $_.VolumeName } })
  uptime_hours = [math]::Round(((Get-Date) - $os.LastBootUpTime).TotalHours, 2)
}
"""
    data = powershell_json(ps) or {}
    data["collected_at"] = now_iso()
    data["agent_version"] = AGENT_VERSION
    return data


def spawn_detached(argv: list[str]) -> None:
    """Launch a GUI/app process without inheriting our pipes (no hang, no leak)."""
    subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def app_open(name: str, extra: str | None = None) -> dict[str, Any]:
    key = (name or "").strip().lower()
    if key not in APP_ALLOWLIST:
        raise PermissionError(f"Application not allowlisted: {name}")
    target = APP_ALLOWLIST[key]
    if target == "whatsapp":
        if extra and extra.startswith("draft:"):
            payload = extra[len("draft:"):]
            os.startfile(f"whatsapp://send?text={urllib.parse.quote(payload)}")
            return {"opened": "whatsapp", "mode": "draft_prefilled", "draft_chars": len(payload)}
        spawn_detached(["cmd", "/c", "start", "", "whatsapp://"])
        return {"opened": "whatsapp", "mode": "app"}
    if target in {"chrome", "msedge", "firefox"} and extra and extra.startswith("http"):
        spawn_detached(["cmd", "/c", "start", "", extra])
        return {"opened": target, "url": extra}
    spawn_detached(["cmd", "/c", "start", "", target])
    return {"opened": target}


def browser_open(url: str) -> dict[str, Any]:
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("Only http(s) URLs can be opened")
    os.startfile(url)
    return {"url": url, "opened": True}


def app_list() -> dict[str, Any]:
    data = powershell_json(
        "Get-Process | Where-Object { $_.MainWindowTitle } | "
        "Select-Object Name, Id, MainWindowTitle | Sort-Object Name -Unique"
    )
    rows = data if isinstance(data, list) else ([data] if data else [])
    return {"applications": rows[:50]}


def app_close(process_name: str) -> dict[str, Any]:
    name = (process_name or "").strip()
    if not name.replace(".exe", "").replace(" ", "").replace("-", "").isalnum():
        raise ValueError("Invalid process name")
    script = (
        f"$p = Get-Process -Name '{name.replace('.exe', '')}' -ErrorAction SilentlyContinue; "
        "if (-not $p) { 'not_running' } else { $closed = $p | Where-Object { $_.MainWindowHandle -ne 0 } | "
        "ForEach-Object { $_.CloseMainWindow() }; if ($closed -contains $true) { 'close_requested' } else { 'no_window' } }"
    )
    code, out, err = run_ps(script)
    if code != 0:
        raise RuntimeError(clip(err, 300))
    return {"process": name, "outcome": out.strip()}


def fs_list(path: str, allowed_roots: list[str]) -> dict[str, Any]:
    target = resolve_confined(path, allowed_roots)
    if not target.is_dir():
        raise ValueError("Not a directory")
    entries = []
    for entry in sorted(target.iterdir())[:200]:
        try:
            stat = entry.stat()
        except OSError:
            continue
        entries.append({
            "name": entry.name,
            "is_dir": entry.is_dir(),
            "size_bytes": stat.st_size if entry.is_file() else None,
            "modified": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        })
    return {"path": str(target), "entries": entries}


def fs_search(root: str, pattern: str, allowed_roots: list[str]) -> dict[str, Any]:
    base = resolve_confined(root, allowed_roots)
    if not base.is_dir():
        raise ValueError("Search root must be a directory")
    if not pattern or any(ch in pattern for ch in "\\/"):
        raise ValueError("Pattern must be a simple file name fragment")
    hits = []
    needle = pattern.lower()
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in PROTECTED_NAMES][:50]
        for filename in filenames:
            if needle in filename.lower():
                full = Path(dirpath) / filename
                hits.append({"path": str(full), "size_bytes": full.stat().st_size})
                if len(hits) >= MAX_SEARCH_RESULTS:
                    return {"root": str(base), "matches": hits, "truncated": True}
    return {"root": str(base), "matches": hits, "truncated": False}


def fs_read(path: str, allowed_roots: list[str]) -> dict[str, Any]:
    target = resolve_confined(path, allowed_roots)
    if not target.is_file():
        raise ValueError("Not a file")
    if target.stat().st_size > MAX_READ_BYTES:
        raise ValueError(f"File too large (>{MAX_READ_BYTES} bytes)")
    content = target.read_text(encoding="utf-8", errors="replace")
    return {"path": str(target), "content": clip(content), "size_bytes": target.stat().st_size}


def fs_mkdir(path: str, allowed_roots: list[str]) -> dict[str, Any]:
    target = resolve_confined(path, allowed_roots)
    target.mkdir(parents=True, exist_ok=False)
    return {"created": str(target)}


def fs_write(path: str, content: str, mode: str, allowed_roots: list[str]) -> dict[str, Any]:
    target = resolve_confined(path, allowed_roots)
    if target.exists() and mode == "create":
        raise ValueError("File already exists (mode=create)")
    with open(target, "a" if mode == "append" else "w", encoding="utf-8") as handle:
        handle.write(content)
    return {"path": str(target), "mode": mode, "bytes": len(content.encode("utf-8"))}


def fs_copy(source: str, destination: str, allowed_roots: list[str]) -> dict[str, Any]:
    src = resolve_confined(source, allowed_roots)
    dst = resolve_confined(destination, allowed_roots)
    if not src.is_file():
        raise ValueError("Source must be a file")
    if dst.is_dir():
        dst = dst / src.name
    shutil.copy2(src, dst)
    return {"source": str(src), "destination": str(dst)}


def fs_rename(path: str, new_name: str, allowed_roots: list[str]) -> dict[str, Any]:
    src = resolve_confined(path, allowed_roots)
    if not new_name or any(ch in new_name for ch in "\\/"):
        raise ValueError("new_name must be a plain name")
    dst = resolve_confined(str(src.parent / new_name), allowed_roots)
    src.rename(dst)
    return {"from": str(src), "to": str(dst)}


def fs_move(source: str, destination: str, allowed_roots: list[str]) -> dict[str, Any]:
    src = resolve_confined(source, allowed_roots)
    dst = resolve_confined(destination, allowed_roots)
    if dst.is_dir():
        dst = dst / src.name
    shutil.move(str(src), str(dst))
    return {"from": str(src), "to": str(dst)}


def fs_delete(path: str, allowed_roots: list[str]) -> dict[str, Any]:
    target = resolve_confined(path, allowed_roots)
    if target.is_dir():
        # Recursive folder deletion is never automatic.
        raise PermissionError("Recursive folder deletion is not supported by the agent")
    target.unlink()
    return {"deleted": str(target)}


def docker_ps() -> dict[str, Any]:
    def sh(cmd: list[str]) -> Any:
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None
        return completed.stdout.strip() if completed.returncode == 0 else None

    containers = sh(["wsl", "-e", "docker", "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}"])
    images = sh(["wsl", "-e", "docker", "images", "--format", "{{.Repository}}:{{.Tag}}\t{{.Size}}"])
    return {
        "docker_available": containers is not None,
        "containers": [line for line in (containers or "").splitlines() if line][:50],
        "images": [line for line in (images or "").splitlines() if line][:50],
    }


def git_status(repo: str, allowed_roots: list[str]) -> dict[str, Any]:
    root = resolve_confined(repo, allowed_roots)
    if not (root / ".git").exists():
        raise ValueError("Not a git repository")
    completed = subprocess.run(
        ["git", "-C", str(root), "status", "--short", "--branch"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(clip(completed.stderr, 300))
    return {"repo": str(root), "status": clip(completed.stdout)}


def terminal_run(command: str, cwd: str | None, allowed_roots: list[str]) -> dict[str, Any]:
    normalized = " ".join((command or "").split())
    if not any(normalized == prefix or normalized.startswith(prefix + " ") for prefix in TERMINAL_ALLOWLIST):
        raise PermissionError("Command is not in the agent's allowlist")
    workdir = str(resolve_confined(cwd, allowed_roots)) if cwd else None
    completed = subprocess.run(
        normalized, shell=True, cwd=workdir, capture_output=True, text=True, timeout=120, check=False,
    )
    return {
        "command": normalized,
        "exit_code": completed.returncode,
        "stdout": clip(completed.stdout),
        "stderr": clip(completed.stderr),
    }


def whatsapp_draft(text: str) -> dict[str, Any]:
    if not text.strip():
        raise ValueError("Draft text is required")
    os.startfile(f"whatsapp://send?text={urllib.parse.quote(text[:4000])}")
    return {
        "draft_opened": True,
        "draft_chars": len(text),
        "note": "WhatsApp opened with the draft; the owner sends it manually.",
    }


# ---------------------------------------------------------------------------
# Desktop interaction engine (Mission 16)
#
# Pure Win32 via ctypes in the agent process: no PowerShell startup cost, no
# cross-process foreground race, no compile lock. Targeting is by process name
# (validated); the foreground handle is re-checked immediately before input.
# ---------------------------------------------------------------------------

_IS_WINDOWS = platform.system() == "Windows"
_user32 = None
_kernel32 = None
if _IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsZoomed.argtypes = [wintypes.HWND]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

_WNDENUMPROC = None
if _IS_WINDOWS:
    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

KEY_COMBOS = {
    "^a", "^c", "^v", "^s", "^z", "^f", "^w", "^t", "^n",
    "{ENTER}", "{TAB}", "{ESC}", "{BACKSPACE}", "{DELETE}",
    "{UP}", "{DOWN}", "{LEFT}", "{RIGHT}", "{HOME}", "{END}",
    "{PGUP}", "{PGDN}", "^+s", "^+t",
}

_VK_SPECIALS = {
    "{ENTER}": 0x0D, "{TAB}": 0x09, "{ESC}": 0x1B, "{BACKSPACE}": 0x08,
    "{DELETE}": 0x2E, "{UP}": 0x26, "{DOWN}": 0x28, "{LEFT}": 0x25,
    "{RIGHT}": 0x27, "{HOME}": 0x24, "{END}": 0x23, "{PGUP}": 0x21, "{PGDN}": 0x22,
}
_VK_CONTROL = 0x11
_VK_SHIFT = 0x10
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_INPUT_KEYBOARD = 1


def _require_windows() -> None:
    if not _IS_WINDOWS:
        raise PermissionError("Desktop interaction requires Windows")


if _IS_WINDOWS:

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        # Present only so the INPUT union has its real Windows size (40 bytes
        # on 64-bit); SendInput rejects inputs whose cbSize is smaller.
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    class _INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    _user32.SendInput.argtypes = [
        wintypes.UINT,
        ctypes.POINTER(_INPUT),
        ctypes.c_int,
    ]
    _user32.SendInput.restype = wintypes.UINT


def _process_image_name(pid: int) -> str:
    handle = _kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if not _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return Path(buffer.value).name.lower()
    finally:
        _kernel32.CloseHandle(handle)


def _find_window(process_name: str) -> int:
    """First visible top-level window of ``process_name`` (e.g. notepad)."""
    _require_windows()
    wanted = process_name.lower().removesuffix(".exe") + ".exe"
    found: list[int] = []

    def callback(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value and _process_image_name(pid.value) == wanted:
            found.append(hwnd)
            return False
        return True

    _user32.EnumWindows(_WNDENUMPROC(callback), 0)
    return found[0] if found else 0


def _activate(hwnd: int) -> bool:
    foreground = _user32.GetForegroundWindow()
    target_tid = _user32.GetWindowThreadProcessId(hwnd, None)
    foreground_tid = _user32.GetWindowThreadProcessId(foreground, None)
    current_tid = _kernel32.GetCurrentThreadId()
    attached_fg = bool(_user32.AttachThreadInput(current_tid, foreground_tid, True))
    attached_target = bool(_user32.AttachThreadInput(current_tid, target_tid, True))
    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        _user32.ShowWindow(hwnd, 5)  # SW_SHOW
        _user32.SetForegroundWindow(hwnd)
    finally:
        if attached_target:
            _user32.AttachThreadInput(current_tid, target_tid, False)
        if attached_fg:
            _user32.AttachThreadInput(current_tid, foreground_tid, False)
    time.sleep(0.2)
    return _user32.GetForegroundWindow() == hwnd


def _validated_process(name: str) -> str:
    cleaned = (name or "").strip().removesuffix(".exe")
    if not cleaned or not all(ch.isalnum() or ch in "-_." for ch in cleaned):
        raise ValueError("Invalid process name")
    if cleaned.lower() in PROTECTED_PROCESSES:
        raise PermissionError(f"Refusing to control protected system process: {cleaned}")
    return cleaned


def window_list() -> dict[str, Any]:
    _require_windows()
    rows: list[dict[str, Any]] = []

    def callback(hwnd, _lparam):
        if len(rows) >= 60 or not _user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        image = _process_image_name(pid.value) if pid.value else ""
        length = _user32.GetWindowTextLengthW(hwnd)
        if image and length:
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value.strip():
                rows.append({"process": image.removesuffix(".exe"), "pid": pid.value,
                             "title": buf.value, "hwnd": int(hwnd)})
        return True

    _user32.EnumWindows(_WNDENUMPROC(callback), 0)
    return {"windows": rows}


def window_action(process: str, action: str) -> dict[str, Any]:
    name = _validated_process(process)
    hwnd = _find_window(name)
    if not hwnd:
        raise RuntimeError(f"No visible window for process: {name}")
    if action in ("focus", "restore"):
        if not _activate(hwnd):
            raise RuntimeError("Windows refused to bring the target window to the foreground")
        outcome = "focused"
    else:
        _user32.ShowWindow(hwnd, 6 if action == "minimize" else 3)
        outcome = f"{action}ed"
    return {"process": name, "action": action, "outcome": outcome}


def _send_input(events: list[tuple[int, int, int]]) -> None:
    """events: (vk_or_scan, flags, is_unicode)."""
    inputs = (_INPUT * len(events))()
    for index, (scan, flags, _unicode) in enumerate(events):
        inputs[index].type = _INPUT_KEYBOARD
        inputs[index].ki = _KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=None)
    sent = _user32.SendInput(len(events), inputs, ctypes.sizeof(_INPUT))
    if sent != len(events):
        raise RuntimeError("Windows rejected part of the keyboard input")


def _key_events(vk: int, *, down: bool) -> tuple[int, int, int]:
    flags = 0 if down else _KEYEVENTF_KEYUP
    return (vk, flags, 0)


def _focus_for_input(name: str) -> int:
    hwnd = _find_window(name)
    if not hwnd:
        raise RuntimeError(f"No visible window for process: {name}")
    if not _activate(hwnd):
        raise RuntimeError("Windows refused to bring the target window to the foreground")
    if _user32.GetForegroundWindow() != hwnd:
        raise RuntimeError("Target window is not in the foreground; input aborted")
    return hwnd


def input_type(process: str, text: str) -> dict[str, Any]:
    name = _validated_process(process)
    if not text or len(text) > MAX_TYPE_CHARS:
        raise ValueError(f"text must be 1..{MAX_TYPE_CHARS} characters")
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in text):
        raise ValueError("text contains unsupported control characters")
    _focus_for_input(name)
    events: list[tuple[int, int, int]] = []
    for ch in text:
        if ch == "\n":
            events += [_key_events(0x0D, down=True), _key_events(0x0D, down=False)]
        elif ch == "\t":
            events += [_key_events(0x09, down=True), _key_events(0x09, down=False)]
        else:
            scan = ord(ch)
            events += [(scan, _KEYEVENTF_UNICODE, 1), (scan, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, 1)]
    _send_input(events)
    return {"process": name, "chars": len(text), "method": "unicode_input"}


def input_keys(process: str, keys: str) -> dict[str, Any]:
    name = _validated_process(process)
    if keys not in KEY_COMBOS:
        raise PermissionError(f"Key combination not allowed: {keys}")
    _focus_for_input(name)
    modifiers: list[int] = []
    rest = keys
    while rest[:1] in {"^", "+"}:
        modifiers.append(_VK_CONTROL if rest[0] == "^" else _VK_SHIFT)
        rest = rest[1:]
    if rest in _VK_SPECIALS:
        vk = _VK_SPECIALS[rest]
    elif len(rest) == 1 and rest.isalnum():
        vk = ord(rest.upper())
    else:
        raise PermissionError(f"Key combination not allowed: {keys}")
    events: list[tuple[int, int, int]] = [_key_events(mod, down=True) for mod in modifiers]
    events += [_key_events(vk, down=True), _key_events(vk, down=False)]
    events += [_key_events(mod, down=False) for mod in reversed(modifiers)]
    _send_input(events)
    return {"process": name, "keys": keys}


def screen_capture(path: str | None, allowed_roots: list[str]) -> dict[str, Any]:
    if path:
        target = resolve_confined(path, allowed_roots)
    else:
        if not allowed_roots:
            raise PermissionError("No allowed directories are configured")
        base = Path(allowed_roots[0]).expanduser().resolve()
        shot_dir = base / "nexora-screenshots"
        shot_dir.mkdir(parents=True, exist_ok=True)
        target = shot_dir / f"screen-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    ps = r"""
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
$graphics = [System.Drawing.Graphics]::FromImage($bmp)
$graphics.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$bmp.Save($env:NEXORA_AGENT_SHOT, [System.Drawing.Imaging.ImageFormat]::Png)
$graphics.Dispose(); $bmp.Dispose()
"$($bounds.Width)x$($bounds.Height)"
"""
    env = dict(os.environ)
    env["NEXORA_AGENT_SHOT"] = str(target)
    completed = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True, text=True, timeout=60, env=env, check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(clip(completed.stderr, 300))
    size = target.stat().st_size if target.exists() else 0
    return {
        "path": str(target),
        "resolution": (completed.stdout or "").strip(),
        "size_bytes": size,
        "note": "Screenshot stays on this computer; only metadata is reported.",
    }


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


def execute(capability: str, args: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    if capability not in CAPABILITIES:
        raise PermissionError(f"Unknown capability: {capability}")
    roots = config.get("allowed_roots") or []
    a = args or {}
    if capability == "system.info":
        return system_info()
    if capability == "app.open":
        return app_open(a.get("name", ""), a.get("extra"))
    if capability == "app.list":
        return app_list()
    if capability == "app.close":
        return app_close(a.get("process", ""))
    if capability == "browser.open":
        return browser_open(a.get("url", ""))
    if capability == "fs.list":
        return fs_list(a.get("path", ""), roots)
    if capability == "fs.search":
        return fs_search(a.get("root", ""), a.get("pattern", ""), roots)
    if capability == "fs.read":
        return fs_read(a.get("path", ""), roots)
    if capability == "fs.mkdir":
        return fs_mkdir(a.get("path", ""), roots)
    if capability == "fs.write":
        return fs_write(a.get("path", ""), a.get("content", ""), a.get("mode", "overwrite"), roots)
    if capability == "fs.copy":
        return fs_copy(a.get("source", ""), a.get("destination", ""), roots)
    if capability == "fs.rename":
        return fs_rename(a.get("path", ""), a.get("new_name", ""), roots)
    if capability == "fs.move":
        return fs_move(a.get("source", ""), a.get("destination", ""), roots)
    if capability == "fs.delete":
        return fs_delete(a.get("path", ""), roots)
    if capability == "docker.ps":
        return docker_ps()
    if capability == "git.status":
        return git_status(a.get("repo", ""), roots)
    if capability == "terminal.run":
        return terminal_run(a.get("command", ""), a.get("cwd"), roots)
    if capability == "comm.whatsapp_draft":
        return whatsapp_draft(a.get("text", ""))
    if capability == "window.list":
        return window_list()
    if capability in {"window.focus", "window.minimize", "window.maximize", "window.restore"}:
        return window_action(a.get("process", ""), capability.split(".", 1)[1])
    if capability == "input.type":
        return input_type(a.get("process", ""), a.get("text", ""))
    if capability == "input.keys":
        return input_keys(a.get("process", ""), a.get("keys", ""))
    if capability == "screen.capture":
        return screen_capture(a.get("path"), roots)
    raise PermissionError(f"Unsupported capability: {capability}")


# ---------------------------------------------------------------------------
# Cloud link
# ---------------------------------------------------------------------------


class AgentClient:
    def __init__(self, config: dict[str, Any]) -> None:
        self.base = config["api_base"].rstrip("/")
        self.token = config["agent_token"]
        self.device_id = config.get("device_id")

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "User-Agent": f"NEXORA-Local-Agent/{AGENT_VERSION}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                return json.loads(response.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc

    def heartbeat(self) -> dict[str, Any]:
        return self.request("POST", "/api/v1/computer/agent/heartbeat", {
            "agent_version": AGENT_VERSION,
            "status": "online",
        })

    def poll(self) -> dict[str, Any] | None:
        return self.request("POST", "/api/v1/computer/agent/poll", {}).get("task")

    def submit(self, task_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/api/v1/computer/agent/tasks/{task_id}/result", payload)


def run_once(client: AgentClient, config: dict[str, Any]) -> bool:
    """Process at most one task. Returns True when a task was handled."""
    task = client.poll()
    if not task:
        return False
    task_id = task["id"]
    capability = task["capability"]
    started = time.perf_counter()
    print(f"[{now_iso()}] task {task_id} {capability} args={json.dumps(task.get('args', {}))[:200]}")
    try:
        result = execute(capability, task.get("args") or {}, config)
        duration = int((time.perf_counter() - started) * 1000)
        client.submit(task_id, {
            "status": "completed",
            "result": result,
            "duration_ms": duration,
        })
        print(f"[{now_iso()}] task {task_id} completed in {duration}ms")
    except Exception as exc:  # report the failure; never retry blindly
        duration = int((time.perf_counter() - started) * 1000)
        code = "PERMISSION_DENIED" if isinstance(exc, PermissionError) else "EXECUTION_FAILED"
        try:
            client.submit(task_id, {
                "status": "failed",
                "error_code": code,
                "error_message": clip(f"{type(exc).__name__}: {exc}", 800),
                "duration_ms": duration,
            })
        except Exception as submit_exc:
            print(f"[{now_iso()}] result submission failed: {submit_exc}")
        print(f"[{now_iso()}] task {task_id} failed: {code}: {exc}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="NEXORA Windows Local Agent")
    parser.add_argument("--config", default=str(Path(__file__).with_name("agent_config.json")))
    parser.add_argument("--once", action="store_true", help="poll once and exit")
    parser.add_argument("--interval", type=float, default=10.0, help="idle poll interval seconds")
    parser.add_argument("--max-iterations", type=int, default=0, help="0 = unlimited")
    args = parser.parse_args()

    config_path = Path(args.config)
    if not config_path.is_file():
        print(f"Missing config: {config_path} (pair the agent in NEXORA web first)")
        return 2
    config = json.loads(config_path.read_text(encoding="utf-8"))
    for required in ("api_base", "agent_token"):
        if not config.get(required):
            print(f"Config missing {required}")
            return 2
    if platform.system() != "Windows":
        print("WARNING: not running on Windows; Windows capabilities will fail.")

    client = AgentClient(config)
    print(f"[{now_iso()}] NEXORA agent {AGENT_VERSION} -> {client.base}")
    iterations = 0
    while True:
        iterations += 1
        try:
            beat = client.heartbeat()
            if beat.get("paused"):
                print(f"[{now_iso()}] agent is paused by the owner; idle")
            else:
                handled = run_once(client, config)
                if not handled and not args.once:
                    time.sleep(max(2.0, args.interval))
        except Exception as exc:
            print(f"[{now_iso()}] agent loop error: {type(exc).__name__}: {exc}")
            if args.once:
                return 1
            time.sleep(max(5.0, args.interval))
        if args.once:
            return 0
        if args.max_iterations and iterations >= args.max_iterations:
            return 0


if __name__ == "__main__":
    sys.exit(main())
