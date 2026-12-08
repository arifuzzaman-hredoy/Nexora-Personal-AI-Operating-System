# mypy: ignore-errors
"""Computer-control security policy: path confinement, command allowlist,
secret protection, output redaction, dangerous-command blocking.

Everything fails closed. There is no unrestricted shell. There is no arbitrary
private-folder scanning. Protected system directories are always off-limits.
Secret-shaped files are blocked from reads/edits and outputs are redacted.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
from pathlib import Path

from app.core.config import get_settings

# ---------------------------------------------------------------------------
# Protected locations
# ---------------------------------------------------------------------------

PROTECTED_DIR_NAMES = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "__pycache__",
    ".nexora_backups",
}

PROTECTED_ABSOLUTE_PREFIXES_WINDOWS = (
    r"C:\Windows",
    r"C:\Program Files",
    r"C:\Program Files (x86)",
    r"C:\ProgramData",
    r"C:\Users\Public",
    r"C:\Recovery",
    r"C:\$Recycle.Bin",
)

PROTECTED_ABSOLUTE_PREFIXES_POSIX = (
    "/etc",
    "/bin",
    "/sbin",
    "/usr",
    "/boot",
    "/proc",
    "/sys",
    "/dev",
    "/var",
    "/root",
    "/lib",
    "/lib64",
    "/opt",
    "/snap",
    "/System",
    "/Library",
    "/private",
)

SECRET_FILE_PATTERNS = (
    re.compile(r"(?i)^\.env(\.|$)"),
    re.compile(r"(?i)\.env$"),
    re.compile(r"(?i)^\.env\.[\w.-]+$"),
    re.compile(r"(?i)\.pem$"),
    re.compile(r"(?i)\.key$"),
    re.compile(r"(?i)\.p12$"),
    re.compile(r"(?i)\.pfx$"),
    re.compile(r"(?i)\.kdbx$"),
    re.compile(r"(?i)\.keystore$"),
    re.compile(r"(?i)\.jks$"),
    re.compile(r"(?i)^id_(rsa|ed25519|ecdsa|dsa)(\.pub)?$"),
    re.compile(r"(?i)^credentials(\.json|\.xml|\.yml|\.yaml)?$"),
    re.compile(r"(?i)^secrets(\.[\w.-]+)?$"),
    re.compile(r"(?i)\.secret$"),
    re.compile(r"(?i)^\.(npmrc|pypirc|netrc)$"),
    re.compile(r"(?i)^\.?htpasswd$"),
    re.compile(r"(?i)^appsettings\..*\.json$"),
    re.compile(r"(?i)^(private_key|privatekey|secret_key|api_key).*$"),
)

SECRET_VALUE_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"gho_[A-Za-z0-9]{20,}"),
    re.compile(r"ghu_[A-Za-z0-9]{20,}"),
    re.compile(r"ghs_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password|passwd|authorization)\s*[:=]\s*\S+"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),  # JWT
)

DANGEROUS_TOKENS = {
    "sudo",
    "su",
    "runas",
    "doas",
    "rm",
    "rmdir",
    "del",
    "erase",
    "rd",
    "remove-item",
    "ri",
    "clear-content",
    "format",
    "mkfs",
    "diskpart",
    "fdisk",
    "dd",
    "shutdown",
    "restart-computer",
    "stop-computer",
    "logoff",
    "halt",
    "reboot",
    "kill",
    "taskkill",
    "stop-process",
    "pkill",
    "killall",
    "chmod",
    "chown",
    "icacls",
    "cacls",
    "attrib",
    "takeown",
    "reg",
    "reg.exe",
    "regedit",
    "net",
    "netsh",
    "sc",
    "schtasks",
    "crontab",
    "iptables",
    "ufw",
    "firewall-cmd",
    "nft",
    "mount",
    "umount",
    "curl",
    "wget",
    "iwr",
    "invoke-webrequest",
    "invoke-restmethod",
    "irm",
    "invoke-expression",
    "iex",
    "powershell",
    "powershell.exe",
    "pwsh",
    "cmd",
    "cmd.exe",
    "bash",
    "sh",
    "zsh",
    "fish",
    "wsl",
    "ssh",
    "scp",
    "sftp",
    "ftp",
    "telnet",
    "nc",
    "ncat",
    "socat",
    "netcat",
    "docker",
    "podman",
    "kubectl",
    "k9s",
    "helm",
    "terraform",
    "ansible",
    "puppet",
    "chef",
    "salt",
    "vagrant",
    "pip",
    "pip3",
    "pipx",
    "uv",
    "poetry",
    "conda",
    "mamba",
    "apt",
    "apt-get",
    "yum",
    "dnf",
    "zypper",
    "pacman",
    "brew",
    "snap",
    "winget",
    "choco",
    "scoop",
    "msiexec",
    "npm-exec-npm",
    "certutil",
    "bitsadmin",
    "mshta",
    "regsvr32",
    "rundll32",
    "installutil",
    "msbuild",
    "csc",
    "cl",
    "gcc",
    "g++",
    "make",
    "cmake",
}

DANGEROUS_SUBSTRINGS = (
    ";",
    "|",
    "&",
    "`",
    "$(",
    ">",
    "<",
    "\n",
    "\r",
    "\x00",
)

DANGEROUS_ARG_TOKENS = {
    "-f",
    "--force",
    "--force-with-lease",
    "--hard",
    "-d",
    "-D",
    "--delete",
    "--exec",
    "--extcmd",
    "--upload-pack",
    "--receive-pack",
    "--output",
    "-o",
    "--out",
    "--output-file",
    "--push",
    "--publish",
    "--unsafe",
    "--insecure",
    "--no-verify",
    "--system",
    "--global",
    "--user",
    "--cache-dir",
    "--prefix",
    "--target",
    "--destdir",
    "--root",
    "-C",
    "-c",
    "--config",
    "--plugins-dir",
    "--load",
    "--require",
    "--preload",
    "-r",
    "--eval",
    "-e",
    "--command",
    "--script",
    "--script-file",
}


class PolicyViolation(Exception):
    """A security policy check failed; operation is denied."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# Roots
# ---------------------------------------------------------------------------


def _repo_root() -> Path:
    # apps/api/app/modules/computer/policy.py → repo root
    return Path(__file__).resolve().parents[5]


def allowed_roots() -> list[Path]:
    """Explicit directory allowlist. Defaults to the NEXORA repo root only."""
    raw = get_settings().computer_allowed_directories_raw.strip()
    entries = [part.strip() for part in re.split(r"[;,]", raw) if part.strip()] if raw else []
    roots: list[Path] = []
    for entry in entries:
        try:
            roots.append(Path(entry).expanduser().resolve())
        except Exception:  # noqa: S112
            continue
    if not roots:
        try:  # noqa: SIM105
            roots.append(_repo_root())
        except Exception:  # noqa: S110
            pass
    # De-duplicate + drop non-directory roots that can't be created.
    seen: set[str] = set()
    result: list[Path] = []
    for root in roots:
        key = str(root).lower() if os.name == "nt" else str(root)
        if key in seen:
            continue
        seen.add(key)
        result.append(root)
    return result


def _norm(path: Path) -> str:
    return str(path).lower() if os.name == "nt" else str(path)


def _is_relative_to(child: Path, root: Path) -> bool:
    try:
        child.relative_to(root)
        return True
    except ValueError:
        return False


def _check_protected_absolute(resolved: Path) -> None:
    text = str(resolved)
    lowered = text.lower()
    user_profile = os.environ.get("USERPROFILE", "").lower()
    appdata = os.environ.get("APPDATA", "").lower()
    localappdata = os.environ.get("LOCALAPPDATA", "").lower()
    home = str(Path.home()).lower()
    extra_windows = []
    if user_profile:
        extra_windows.extend(
            [
                user_profile + r"\appdata",
                user_profile + r"\.ssh",
                user_profile + r"\.aws",
                user_profile + r"\.azure",
                user_profile + r"\.gnupg",
                user_profile + r"\.config",
            ]
        )
    if appdata:
        extra_windows.append(appdata)
    if localappdata:
        extra_windows.append(localappdata)
    extra_posix = [
        home + "/.ssh",
        home + "/.aws",
        home + "/.azure",
        home + "/.gnupg",
        home + "/.config",
        home + "/.kube",
        home + "/.docker",
    ]
    for prefix in PROTECTED_ABSOLUTE_PREFIXES_WINDOWS + tuple(extra_windows):
        if (
            lowered == prefix.lower()
            or lowered.startswith(prefix.lower() + os.sep.lower())
            or lowered.startswith(prefix.lower() + "/")
        ):
            raise PolicyViolation("PROTECTED_DIRECTORY", f"protected system directory: {resolved}")
    if os.name != "nt":
        for prefix in PROTECTED_ABSOLUTE_PREFIXES_POSIX + tuple(extra_posix):
            if text == prefix or text.startswith(prefix + os.sep):
                raise PolicyViolation(
                    "PROTECTED_DIRECTORY", f"protected system directory: {resolved}"
                )


def check_secret_file(resolved: Path) -> None:
    name = resolved.name
    for pattern in SECRET_FILE_PATTERNS:
        if pattern.search(name):
            raise PolicyViolation("SECRET_FILE_BLOCKED", f"secret-shaped file blocked: {name}")
    lowered_parts = {part.lower() for part in resolved.parts}
    if lowered_parts & {".ssh", ".aws", ".azure", ".gnupg", ".kube", ".docker"}:
        raise PolicyViolation("SECRET_FILE_BLOCKED", "credential directory blocked")


def resolve_authorized_path(
    raw_path: str, *, must_exist: bool = False, for_write: bool = False
) -> Path:
    """Resolve ``raw_path`` inside an allowlisted root; reject traversal + protected dirs."""
    if not raw_path or raw_path.strip() == "":
        raise PolicyViolation("PATH_REQUIRED", "path is required")
    raw = raw_path.strip()
    if raw.startswith("~"):
        raise PolicyViolation("PATH_TRAVERSAL", "home expansion is not permitted")
    if "\x00" in raw:
        raise PolicyViolation("PATH_TRAVERSAL", "NUL byte in path")

    candidate = Path(raw)
    roots = allowed_roots()
    if not roots:
        raise PolicyViolation("NO_ALLOWED_DIRECTORIES", "no allowlisted directories configured")

    if candidate.is_absolute():
        resolved = candidate.resolve(strict=False)
    else:
        # Relative paths are interpreted against the first allowlisted root.
        resolved = (roots[0] / candidate).resolve(strict=False)

    # Reject literal traversal even if it resolves back inside.
    if any(part == ".." for part in candidate.parts):
        raise PolicyViolation("PATH_TRAVERSAL", "parent-directory traversal is not permitted")

    _check_protected_absolute(resolved)

    inside_root: Path | None = None
    for root in roots:
        root_resolved = root.resolve(strict=False)
        if _is_relative_to(resolved, root_resolved):
            inside_root = root_resolved
            break
    if inside_root is None:
        raise PolicyViolation(
            "PATH_OUTSIDE_ALLOWLIST", f"path is outside allowlisted directories: {raw_path}"
        )

    # Reject any protected directory component inside the path.
    for part in resolved.parts:
        if part.lower() in {name.lower() for name in PROTECTED_DIR_NAMES} and part.lower() in {
            ".git",
            ".hg",
            ".svn",
        }:
            raise PolicyViolation("PROTECTED_DIRECTORY", f"protected directory component: {part}")

    # Symlink escape: real path must still be inside the allowlisted root.
    if resolved.exists():
        real = Path(os.path.realpath(resolved))
        if not _is_relative_to(real, inside_root):
            raise PolicyViolation("SYMLINK_ESCAPE", "symlink escapes allowlisted root")
        resolved = real

    if must_exist and not resolved.exists():
        raise PolicyViolation("NOT_FOUND", f"path does not exist: {raw_path}")
    if for_write:
        check_secret_file(resolved)
    return resolved


def check_working_directory(raw_path: str | None) -> Path:
    """Working directory must live inside an allowlisted root."""
    if raw_path is None or raw_path.strip() == "":
        root = allowed_roots()[0]
    else:
        root = resolve_authorized_path(raw_path, must_exist=True)
    if not root.is_dir():
        raise PolicyViolation("NOT_A_DIRECTORY", "working directory is not a directory")
    return root


def is_protected_scan_dir(name: str) -> bool:
    return name.lower() in {part.lower() for part in PROTECTED_DIR_NAMES}


def is_secret_file_name(name: str) -> bool:
    return any(pattern.search(name) for pattern in SECRET_FILE_PATTERNS)


# ---------------------------------------------------------------------------
# Secret redaction
# ---------------------------------------------------------------------------

REDACTED = "[REDACTED]"

_SENSITIVE_ENV_KEY = re.compile(
    r"(?i)(pass(word)?|secret|token|api[_-]?key|authorization|cookie|master[_-]?key|"
    r"private[_-]?key|session|csrf|totp|credential)"
)


def redact_secrets(text: str) -> str:
    """Best-effort secret scrubbing for command output + file reads."""
    if not text:
        return text
    scrubbed = text
    for pattern in SECRET_VALUE_PATTERNS:
        scrubbed = pattern.sub(REDACTED, scrubbed)
    return scrubbed


def scrubbed_environment() -> dict[str, str]:
    """Minimal scrubbed environment; never passes secrets to child processes."""
    keep = (
        "PATH",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "TEMP",
        "TMP",
        "HOME",
        "USERPROFILE",
        "HOMEDRIVE",
        "HOMEPATH",
        "LANG",
        "LC_ALL",
        "TZ",
        "SHELL",
        "TERM",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMDATA",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "OS",
        "COMPUTERNAME",
    )
    env: dict[str, str] = {}
    for key in keep:
        value = os.environ.get(key)
        if value:
            env[key] = value
    # Hard-drop anything secret-shaped even if added later.
    return {k: v for k, v in env.items() if not _SENSITIVE_ENV_KEY.search(k)}


# ---------------------------------------------------------------------------
# Command allowlist
# ---------------------------------------------------------------------------

# Allowlisted command prefixes (argv tokens). Mutation commands are NOT here;
# mutating terminal execution is only available through explicitly separate,
# approval-gated tools, never unrestricted shell.
ALLOWED_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("git", "status"),
    ("git", "diff"),
    ("git", "diff", "--stat"),
    ("git", "diff", "--cached"),
    ("git", "log"),
    ("git", "branch"),
    ("git", "show"),
    ("git", "rev-parse"),
    ("git", "ls-files"),
    ("git", "shortlog"),
    ("git", "describe"),
    ("git", "remote", "-v"),
    ("git", "stash", "list"),
    ("git", "tag"),
    ("git", "merge-base"),
    ("python", "-m", "pytest"),
    ("python3", "-m", "pytest"),
    ("pytest",),
    (".venv/bin/python", "-m", "pytest"),
    ("python", "-m", "ruff", "check"),
    ("python", "-m", "mypy"),
    ("ruff", "check"),
    ("mypy",),
    ("pyright",),
    ("npm", "test"),
    ("npm", "run", "test"),
    ("npm", "run", "build"),
    ("npm", "run", "typecheck"),
    ("npm", "run", "lint"),
    ("npm", "run", "check"),
    ("npx", "tsc", "--noEmit"),
    ("npx", "tsc", "--noEmit", "-p", "tsconfig.json"),
    ("node", "-v"),
    ("node", "--version"),
    ("node", "-e", ""),  # placeholder never matches; kept out below
    ("npm", "-v"),
    ("npm", "--version"),
    ("python", "-V"),
    ("python3", "-V"),
    ("python", "--version"),
    ("alembic", "check"),
    ("alembic", "current"),
    ("alembic", "heads"),
    ("alembic", "history"),
    ("ls",),
    ("pwd",),
    ("dir",),
)

# Remove placeholders.
ALLOWED_COMMANDS = tuple(entry for entry in ALLOWED_COMMANDS if "" not in entry)

# Explicitly hard-denied commands (even if prefixed oddly).
DANGEROUS_COMMANDS = {
    "rm",
    "del",
    "erase",
    "rd",
    "rmdir",
    "remove-item",
    "format",
    "mkfs",
    "dd",
    "shutdown",
    "reboot",
    "kill",
    "killall",
    "pkill",
    "taskkill",
    "curl",
    "wget",
    "iwr",
    "invoke-webrequest",
    "invoke-expression",
    "iex",
    "powershell",
    "pwsh",
    "cmd",
    "bash",
    "sh",
    "zsh",
    "ssh",
    "scp",
    "ftp",
    "telnet",
    "nc",
    "docker",
    "kubectl",
    "terraform",
    "ansible",
    "sudo",
    "su",
    "chmod",
    "chown",
    "reg",
    "net",
    "netsh",
    "schtasks",
    "certutil",
    "bitsadmin",
    "mshta",
    "regsvr32",
    "rundll32",
    "npm-publish",
}


def _norm_token(token: str) -> str:
    name = Path(token.strip("\"'")).name.lower()
    return name[:-4] if name.endswith(".exe") else name


def validate_command(command: str, *, allowed_extra: tuple[tuple[str, ...], ...] = ()) -> list[str]:
    """Validate + split a command line; return argv. Reject injection + dangerous."""
    if not command or not command.strip():
        raise PolicyViolation("COMMAND_REQUIRED", "command is required")
    for bad in DANGEROUS_SUBSTRINGS:
        if bad in command:
            raise PolicyViolation("COMMAND_INJECTION", f"forbidden shell metacharacter: {bad!r}")
    try:
        argv = shlex.split(command, posix=os.name != "nt")
    except ValueError as exc:
        raise PolicyViolation("COMMAND_INVALID", "could not parse command") from exc
    if not argv:
        raise PolicyViolation("COMMAND_REQUIRED", "command is required")
    return validate_argv(argv, allowed_extra=allowed_extra)


def validate_argv(argv: list[str], *, allowed_extra: tuple[tuple[str, ...], ...] = ()) -> list[str]:
    if not argv:
        raise PolicyViolation("COMMAND_REQUIRED", "command is required")
    for token in argv:
        if token in DANGEROUS_SUBSTRINGS or any(bad in token for bad in ("\n", "\r", "\x00")):
            raise PolicyViolation("COMMAND_INJECTION", "forbidden content in argument")
    executable = _norm_token(argv[0])
    if executable in DANGEROUS_COMMANDS or argv[0].lower() in DANGEROUS_TOKENS:
        raise PolicyViolation("DANGEROUS_COMMAND", f"blocked dangerous command: {argv[0]}")
    # `git push`, `git reset`, `git clean`, `git checkout -f`, `git restore`, etc.
    lowered = [token.lower() for token in argv]
    if executable == "git":
        blocked_git = {
            "push",
            "reset",
            "clean",
            "restore",
            "checkout",
            "switch",
            "merge",
            "rebase",
            "cherry-pick",
            "revert",
            "apply",
            "am",
            "format-patch",
            "commit",
            "add",
            "rm",
            "mv",
            "clone",
            "fetch",
            "pull",
            "submodule",
            "worktree",
            "gc",
            "prune",
            "filter-branch",
            "filter-repo",
            "config",
            "init",
            "notes",
            "replace",
            "bisect",
            "sparse-checkout",
        }
        if len(lowered) > 1 and lowered[1] in blocked_git:
            raise PolicyViolation("DANGEROUS_COMMAND", f"blocked git subcommand: {argv[1]}")
    if executable in {"npm", "npx", "node"} and "publish" in lowered:
        raise PolicyViolation("DANGEROUS_COMMAND", "publishing is not permitted")
    for bad_arg in DANGEROUS_ARG_TOKENS:
        if bad_arg in argv:
            # `-c` etc. would inject config/code; `-o`/`--output` writes; `-e` evaluates.
            raise PolicyViolation("DANGEROUS_ARGUMENT", f"blocked dangerous argument: {bad_arg}")
    # `-e`, `--eval` handled above. Block `python -c`, `node -e`, `git -c`.
    if executable in {"python", "python3", ".venv/bin/python"} and (
        "-c" in argv or "--command" in argv
    ):
        raise PolicyViolation("DANGEROUS_ARGUMENT", "python -c is not permitted")

    commands = ALLOWED_COMMANDS + allowed_extra
    matched = False
    for prefix in commands:
        prefix_tokens = list(prefix)
        # Normalize executable name for first token.
        check = list(argv[: len(prefix_tokens)])
        if not check:
            continue
        check[0] = _norm_token(check[0])
        if check == prefix_tokens:
            matched = True
            break
        # Case-insensitive matching on POSIX too.
        if [token.lower() for token in check] == [token.lower() for token in prefix_tokens]:
            matched = True
            break
    if not matched:
        raise PolicyViolation(
            "COMMAND_NOT_ALLOWLISTED", f"command is not on the allowlist: {argv[0]}"
        )
    return argv


def find_executable(name: str) -> str | None:
    return shutil.which(name)


# ---------------------------------------------------------------------------
# Browser policy
# ---------------------------------------------------------------------------

BROWSER_BLOCKED_SCHEMES = {
    "file",
    "javascript",
    "data",
    "vbscript",
    "about",
    "chrome",
    "chrome-extension",
    "ftp",
    "ws",
    "wss",
    "blob",
}
BROWSER_SENSITIVE_HOSTS = {
    "localhost",
    "127.0.0.1",
    "::1",
    "0.0.0.0",  # noqa: S104
    "169.254.169.254",
    "metadata.google.internal",
    "metadata",
    "instance-data",
}

# Actions that always require explicit confirmation (in addition to approval).
BROWSER_CONFIRMATION_REQUIRED = {
    "send",
    "send_message",
    "publish",
    "submit",
    "purchase",
    "checkout",
    "pay",
    "change_settings",
    "delete",
    "remove",
    "transfer",
    "order",
}


def _host_is_private(host: str) -> bool:
    import ipaddress

    host = host.strip("[]").lower()
    if host in BROWSER_SENSITIVE_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def browser_allowed_domains() -> list[str]:
    raw = get_settings().browser_allowed_domains_raw.strip()
    return [part.strip().lower().lstrip(".") for part in raw.split(",") if part.strip()]


def validate_browser_url(url: str) -> str:
    from urllib.parse import urlparse

    if not url or url.strip() == "":
        raise PolicyViolation("URL_REQUIRED", "url is required")
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise PolicyViolation("SCHEME_BLOCKED", f"scheme not permitted: {scheme or '(none)'}")
    if scheme in BROWSER_BLOCKED_SCHEMES:
        raise PolicyViolation("SCHEME_BLOCKED", f"scheme not permitted: {scheme}")
    host = (parsed.hostname or "").lower()
    if not host:
        raise PolicyViolation("HOST_REQUIRED", "URL has no host")
    if _host_is_private(host):
        raise PolicyViolation("PRIVATE_HOST_BLOCKED", f"private/intranet host blocked: {host}")
    allowed = browser_allowed_domains()
    if not allowed:
        raise PolicyViolation("NO_AUTHORIZED_WEBSITES", "no authorized websites configured")
    domain_match = any(host == domain or host.endswith("." + domain) for domain in allowed)
    if not domain_match:
        raise PolicyViolation("DOMAIN_NOT_AUTHORIZED", f"domain not authorized: {host}")
    return url.strip()


def check_browser_action(action: str) -> bool:
    """Whether ``action`` requires explicit confirmation. (Approval is separate.)"""
    return action.lower() in BROWSER_CONFIRMATION_REQUIRED
