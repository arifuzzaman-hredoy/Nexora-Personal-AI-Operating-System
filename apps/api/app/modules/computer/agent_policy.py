# mypy: ignore-errors
"""Computer-agent capability catalogue and permission levels (Mission 15).

The cloud backend and the Windows Local Agent share this catalogue conceptually:
the backend enforces it when creating tasks, and the agent re-validates every
task locally (defense in depth) before executing anything.

Levels:
* 1 DIRECT      - non-destructive, immediately queued when the owner asks.
* 2 CONFIRM     - requires an explicit owner approval before dispatch.
* 3 HIGH_IMPACT - requires owner approval on the web (reauth-capable surface);
                  Telegram alone can never approve these.

Nothing here is a general-purpose shell: every capability has typed arguments
validated by the agent, and the agent refuses unknown capabilities.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Capability:
    name: str
    level: int
    description: str


CAPABILITIES: dict[str, Capability] = {
    "system.info": Capability("system.info", 1, "CPU/RAM/GPU/disk/OS/uptime report"),
    "app.open": Capability("app.open", 1, "Open an allowlisted application"),
    "app.list": Capability("app.list", 1, "List running applications"),
    "app.close": Capability("app.close", 2, "Gracefully close an application"),
    "browser.open": Capability("browser.open", 1, "Open an http(s) URL in the default browser"),
    "fs.list": Capability("fs.list", 1, "List files inside allowed directories"),
    "fs.search": Capability("fs.search", 1, "Search files inside allowed directories"),
    "fs.read": Capability("fs.read", 1, "Read a text document inside allowed directories"),
    "fs.mkdir": Capability("fs.mkdir", 1, "Create a folder inside allowed directories"),
    "fs.copy": Capability("fs.copy", 1, "Copy a file inside allowed directories"),
    "fs.write": Capability("fs.write", 2, "Create/append an ordinary text file"),
    "fs.rename": Capability("fs.rename", 2, "Rename a file inside allowed directories"),
    "fs.move": Capability("fs.move", 2, "Move a file inside allowed directories"),
    "fs.delete": Capability("fs.delete", 3, "Delete a file (permanent)"),
    "docker.ps": Capability("docker.ps", 1, "Inspect Docker containers/images"),
    "git.status": Capability("git.status", 1, "Git status of an allowed repository"),
    "comm.whatsapp_draft": Capability(
        "comm.whatsapp_draft", 2, "Open WhatsApp with a prepared draft (owner sends)"
    ),
    "terminal.run": Capability("terminal.run", 2, "Run an allowlisted development command"),
    # ---- Mission 16: desktop interaction engine ---------------------------
    "window.list": Capability("window.list", 1, "List visible application windows"),
    "window.focus": Capability("window.focus", 1, "Bring an application window to the foreground"),
    "window.minimize": Capability("window.minimize", 1, "Minimize an application window"),
    "window.maximize": Capability("window.maximize", 1, "Maximize an application window"),
    "window.restore": Capability("window.restore", 1, "Restore an application window"),
    "input.type": Capability("input.type", 2, "Type text into a verified target window"),
    "input.keys": Capability("input.keys", 2, "Send an allowlisted key combination"),
    "screen.capture": Capability(
        "screen.capture", 1, "Capture a screenshot locally (metadata only is reported)"
    ),
}

# Executable allowlist for app.open (lower-case process/alias name -> launcher).
APP_ALLOWLIST: dict[str, str] = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "firefox": "firefox",
    "code": "code",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "notepad": "notepad",
    "whatsapp": "whatsapp",
    "explorer": "explorer",
    "file explorer": "explorer",
    "terminal": "wt",
    "windows terminal": "wt",
    "docker desktop": "docker desktop",
    "powershell": "powershell",
}

# Development commands allowed through terminal.run (prefix allowlist).
TERMINAL_ALLOWLIST: tuple[str, ...] = (
    "git status",
    "git log",
    "git diff",
    "docker ps",
    "docker images",
    "pytest",
    "python -m pytest",
    "npm test",
    "npm run typecheck",
)

MAX_TASK_ARGS_CHARS = 20_000
DEFAULT_TASK_TTL_HOURS = 24


def level_for(capability: str) -> int | None:
    cap = CAPABILITIES.get(capability)
    return cap.level if cap else None
