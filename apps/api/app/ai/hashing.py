"""Canonical JSON and approval hashing.

The approval hash commits to *both* the tool name and its canonical arguments.
Any change — a different tool, a reordered key with a changed value, a different
type — produces a different hash, so an approval cannot be replayed against a
modified action.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
        allow_nan=False,
    )


def tool_args_hash(tool: str, args: dict[str, Any]) -> str:
    material = f"{tool}\n{canonical_json(args)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


_SECRET_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{16,}|sk-ant-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|"
    r"gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|Bearer\s+[A-Za-z0-9._~+/=-]{16,}|"
    r"(?:api[_-]?key|token|secret|password|passwd|authorization)\s*[:=]\s*\S+|"
    r"\"(?:api[_-]?key|token|secret|password|passwd|authorization)\"\s*:\s*\"[^\"]+\")",
    re.IGNORECASE,
)

REDACTED = "[REDACTED]"


def _scrub(value: str) -> str:
    try:
        from app.modules.computer.policy import redact_secrets

        value = redact_secrets(value)
    except Exception:
        return _SECRET_RE.sub(REDACTED, value)
    return _SECRET_RE.sub(REDACTED, value)


def preview_for(tool: str, args: dict[str, Any]) -> str:
    """Human-readable diff preview. Secrets scrubbed; values shown as opaque JSON, never HTML.

    Content payloads are hidden in previews (still bound to the exact
    ``args_hash``); sensitive argument values are scrubbed.
    """
    safe_args: dict[str, Any] = dict(args)
    if tool == "fs.create_file" and "content" in safe_args:
        size = len(str(safe_args["content"]))
        safe_args["content"] = f"[{size} chars; hidden in preview; bound by args_hash]"
    if tool == "fs.edit_file":
        for key in ("new_content", "find", "replace"):
            if safe_args.get(key):
                size = len(str(safe_args[key]))
                safe_args[key] = f"[{size} chars; hidden in preview; bound by args_hash]"
    if tool == "terminal.run" and isinstance(safe_args.get("command"), str):
        safe_args["command"] = _scrub(safe_args["command"])
    rendered = json.dumps(safe_args, indent=2, sort_keys=True, ensure_ascii=False, default=str)
    rendered = _scrub(rendered)
    return f"**{tool}**\n\n```json\n{rendered}\n```"
