"""Canonical JSON and approval hashing.

The approval hash commits to *both* the tool name and its canonical arguments.
Any change — a different tool, a reordered key with a changed value, a different
type — produces a different hash, so an approval cannot be replayed against a
modified action.
"""

from __future__ import annotations

import hashlib
import json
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


def preview_for(tool: str, args: dict[str, Any]) -> str:
    """Human-readable diff preview. Values are shown as opaque JSON, never HTML."""
    rendered = json.dumps(args, indent=2, sort_keys=True, ensure_ascii=False, default=str)
    return f"**{tool}**\n\n```json\n{rendered}\n```"
