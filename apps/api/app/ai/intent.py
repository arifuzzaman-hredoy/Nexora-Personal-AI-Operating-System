"""Deterministic intent and mode resolution.

The model never decides the operating mode, and a small set of commands never
need a model at all. Everything else is a conversational turn handled by the
planner.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.authz import OperatingMode


@dataclass(frozen=True, slots=True)
class IntentDecision:
    intent: str
    mode: OperatingMode
    direct_tool: str | None = None
    command: str | None = None


DIRECT_COMMANDS: dict[str, tuple[str, str]] = {
    "/health": ("system_health", "system.health"),
    "/preferences": ("preferences", "settings.get"),
}


def resolve(message: str, *, mode: OperatingMode) -> IntentDecision:
    text = message.strip()
    if text:
        command = text.split(maxsplit=1)[0].lower()
        if command in DIRECT_COMMANDS:
            intent, tool = DIRECT_COMMANDS[command]
            return IntentDecision(intent=intent, mode=mode, direct_tool=tool, command=command)
    return IntentDecision(intent="chat", mode=mode)
