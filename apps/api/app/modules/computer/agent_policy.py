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
    "window.list": Capability(
        "window.list",
        1,
        "List visible windows with exact hwnd/pid/process/title/is_foreground",
    ),
    "window.focus": Capability(
        "window.focus",
        1,
        "Bring an exact window (hwnd/pid/title_contains/process) to the foreground",
    ),
    "window.minimize": Capability(
        "window.minimize", 1, "Minimize an exact target window (hwnd/pid/title_contains/process)"
    ),
    "window.maximize": Capability(
        "window.maximize", 1, "Maximize an exact target window (hwnd/pid/title_contains/process)"
    ),
    "window.restore": Capability(
        "window.restore", 1, "Restore an exact target window (hwnd/pid/title_contains/process)"
    ),
    "input.type": Capability(
        "input.type",
        2,
        "Type text into an exact verified target window (hwnd/pid/title_contains/process)",
    ),
    "input.keys": Capability(
        "input.keys",
        2,
        "Send an allowlisted key combination to an exact target window",
    ),
    "whatsapp.message": Capability(
        "whatsapp.message",
        2,
        "Send a WhatsApp message to a named contact (approval required)",
    ),
    "whatsapp.call": Capability(
        "whatsapp.call",
        2,
        "Start a WhatsApp voice/video call with a named contact (approval required)",
    ),
    # ---- System-wide Jarvis: foreground-window inspection + in-app control -
    "window.active": Capability(
        "window.active",
        1,
        "Report the current foreground window (title, process, hwnd, pid)",
    ),
    "ui.elements": Capability(
        "ui.elements",
        1,
        "List visible clickable UIA controls in the foreground window",
    ),
    "ui.click": Capability(
        "ui.click",
        1,
        "Click a visible foreground-window control by its label (UI Automation)",
    ),
    "input.type_foreground": Capability(
        "input.type_foreground",
        2,
        "Type text into the current foreground window (approval required)",
    ),
    "input.press_keys": Capability(
        "input.press_keys",
        1,
        "Send an allowlisted key combination to the foreground window",
    ),
    "input.scroll": Capability("input.scroll", 1, "Scroll the foreground window"),
    "media.control": Capability(
        "media.control",
        1,
        "System media transport: play_pause/next/previous/volume_up/volume_down/mute",
    ),
    "screen.capture": Capability(
        "screen.capture", 1, "Capture a screenshot locally (metadata only is reported)"
    ),
    # ---- Mission 17: browser automation (NEXORA-managed profile) ----------
    "browser.session_start": Capability(
        "browser.session_start", 1, "Start a controlled browser session"
    ),
    "browser.session_status": Capability(
        "browser.session_status", 1, "Current browser session, tab and page state"
    ),
    "browser.session_stop": Capability(
        "browser.session_stop", 1, "Stop the browser session immediately"
    ),
    "browser.open_url": Capability(
        "browser.open_url", 1, "Open a public URL in the controlled session"
    ),
    "browser.new_tab": Capability("browser.new_tab", 1, "Open a new tab"),
    "browser.list_tabs": Capability("browser.list_tabs", 1, "List open tabs"),
    "browser.switch_tab": Capability("browser.switch_tab", 1, "Switch to a tab"),
    "browser.close_tab": Capability("browser.close_tab", 1, "Close a tab"),
    "browser.navigate_back": Capability("browser.navigate_back", 1, "Go back in history"),
    "browser.navigate_forward": Capability("browser.navigate_forward", 1, "Go forward in history"),
    "browser.reload": Capability("browser.reload", 1, "Reload the current page"),
    "browser.get_page_info": Capability("browser.get_page_info", 0, "Read page title and URL"),
    "browser.get_visible_text": Capability(
        "browser.get_visible_text", 0, "Read visible public page text"
    ),
    "browser.find_element": Capability("browser.find_element", 1, "Inspect matching page elements"),
    "browser.click": Capability("browser.click", 1, "Click a visible element"),
    "browser.type_text": Capability("browser.type_text", 2, "Type text into a field"),
    "browser.clear_field": Capability("browser.clear_field", 2, "Clear a form field"),
    "browser.select_option": Capability("browser.select_option", 2, "Choose a dropdown option"),
    "browser.scroll": Capability("browser.scroll", 1, "Scroll the page"),
    "browser.screenshot": Capability(
        "browser.screenshot", 1, "Capture the browser viewport locally"
    ),
    "browser.search_web": Capability(
        "browser.search_web", 1, "Search the public web and list results"
    ),
    "browser.upload_file": Capability(
        "browser.upload_file", 2, "Attach a local file to a page input"
    ),
    "browser.list_downloads": Capability(
        "browser.list_downloads", 1, "List downloaded file metadata (never opens files)"
    ),
}

# Executable deny-list for app.open: dangerous system/shell programs that
# dynamic installed-app discovery must never resolve or launch. Benign
# desktop apps are discovered dynamically instead of being allowlist-gated;
# this curated alias map only provides fast paths for well-known apps.
DENIED_APP_STEMS: frozenset[str] = frozenset(
    {
        "cmd",
        "command prompt",
        "powershell",
        "windowspowershell",
        "pwsh",
        "wt",
        "windowsterminal",
        "windows terminal",
        "conhost",
        "regedit",
        "taskmgr",
        "task manager",
        "format",
        "shutdown",
        "diskpart",
        "fdisk",
        "rundll32",
        "msiexec",
        "wscript",
        "cscript",
        "mshta",
        "csrss",
        "lsass",
        "winlogon",
        "wininit",
        "smss",
        "services",
        "svchost",
        "dllhost",
        "dwm",
        "fontdrvhost",
        "registry",
        "system",
        "idle",
        "secure system",
        "memory compression",
        "sihost",
    }
)


def is_denied_app_name(name: str) -> bool:
    """True when ``name`` resolves to a blocked system/shell executable."""
    text = " ".join(str(name or "").strip().lower().split()).strip(" .!?'\"`")
    text = text.replace("\\", "/").rsplit("/", 1)[-1]
    if text.endswith(".exe"):
        text = text[:-4].strip()
    if not text:
        return True
    return text in DENIED_APP_STEMS or text.replace(" ", "") in DENIED_APP_STEMS


# Curated alias fast paths for app.open (lower-case alias -> launcher). This is
# NOT an exclusive allowlist anymore: unknown benign names are resolved by the
# Local Agent's dynamic installed-app discovery.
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
    "file manager": "explorer",
    "this pc": "explorer",
    "my computer": "explorer",
    "terminal": "wt",
    "windows terminal": "wt",
    "docker desktop": "docker desktop",
    "powershell": "powershell",
    "tiktok": "tiktok",
    "facebook": "facebook",
    "instagram": "instagram",
    "telegram": "telegram",
    "discord": "discord",
    "twitter": "twitter",
    "x": "twitter",
    "youtube": "youtube",
    "spotify": "spotify",
    "calculator": "calc",
    "calc": "calc",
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

# Foreground key presses (input.press_keys): same allowlist the Local Agent
# enforces. Friendly voice names map to these tokens agent-side too.
FOREGROUND_KEY_COMBOS: frozenset[str] = frozenset(
    {
        "^a", "^c", "^v", "^s", "^z", "^f", "^w", "^t", "^n",
        "{ENTER}", "{TAB}", "{ESC}", "{BACKSPACE}", "{DELETE}",
        "{UP}", "{DOWN}", "{LEFT}", "{RIGHT}", "{HOME}", "{END}",
        "{PGUP}", "{PGDN}", "^+s", "^+t", "^{TAB}",
    }
)

MEDIA_CONTROL_ACTIONS: frozenset[str] = frozenset(
    {"play_pause", "next", "previous", "volume_up", "volume_down", "mute"}
)

# UI labels that must never be auto-clicked (destructive system actions are
# L4/L5 and stay blocked even when they appear in the foreground window).
DESTRUCTIVE_UI_LABELS: frozenset[str] = frozenset(
    {
        "delete", "format", "uninstall", "shutdown", "restart",
        "factory reset", "erase disk", "wipe",
    }
)


def is_destructive_ui_label(label: str) -> bool:
    text = " ".join(str(label or "").strip().lower().split())
    return text in DESTRUCTIVE_UI_LABELS


MAX_TASK_ARGS_CHARS = 20_000
DEFAULT_TASK_TTL_HOURS = 24

# Capabilities that act on a specific window. Step 5 precision targeting: the
# caller may (and for typing should) identify the window exactly via ``hwnd``
# (optionally cross-checked with ``pid``/``process``/``title_contains``).
# The Local Agent re-validates the same fields fail-closed before acting —
# this backend check is defense-in-depth that rejects malformed targets long
# before a task is queued.
WINDOW_TARGET_CAPABILITIES = frozenset(
    {
        "window.focus",
        "window.minimize",
        "window.maximize",
        "window.restore",
        "input.type",
        "input.keys",
    }
)


def validate_window_target_args(capability: str, args: dict) -> dict:
    """Validate/normalize window-target fields for window/input capabilities.

    Returns a copy of ``args`` with empty target fields dropped. Raises
    ``ValueError`` (fail closed) when no usable target is present or a field
    is malformed. Non-window capabilities pass through unchanged.
    """
    if capability not in WINDOW_TARGET_CAPABILITIES:
        return dict(args)
    cleaned = dict(args)
    for field in ("process", "hwnd", "pid", "title_contains"):
        value = cleaned.get(field)
        if value is None or value == "" or (isinstance(value, str) and not value.strip()):
            cleaned.pop(field, None)
    process = cleaned.get("process")
    if process is not None:
        if not isinstance(process, str) or not (1 <= len(process.strip()) <= 80):
            raise ValueError("process must be a string of 1..80 characters")
        cleaned["process"] = process.strip()
    for field in ("hwnd", "pid"):
        value = cleaned.get(field)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
        ):
            raise ValueError(f"{field} must be a positive integer")
    title = cleaned.get("title_contains")
    if title is not None:
        if not isinstance(title, str) or not (1 <= len(title.strip()) <= 200):
            raise ValueError("title_contains must be a string of 1..200 characters")
        cleaned["title_contains"] = title.strip()
    if not any(
        field in cleaned for field in ("process", "hwnd", "pid", "title_contains")
    ):
        raise ValueError(
            "A window target is required: pass process, hwnd, pid, or title_contains"
        )
    return cleaned


def level_for(capability: str) -> int | None:
    cap = CAPABILITIES.get(capability)
    return cap.level if cap else None
