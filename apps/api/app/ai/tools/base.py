"""Tool contract and execution context.

Enforcement is central: a tool handler is only reachable through
:meth:`app.ai.tools.registry.ToolRegistry.invoke`, which validates arguments,
checks the permission level, refuses mutating work without a matching
hash-bound approval, honours the emergency pause, applies a timeout, writes an
execution row and appends an audit entry on every path.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authz import Level, OperatingMode
from app.core.config import Settings
from app.modules.users.models import User

EMERGENCY_PAUSE = "AUTONOMY_PAUSED"


class ToolError(Exception):
    """Expected tool failure with a stable code returned to the caller."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ToolArgumentError(ToolError):
    def __init__(self, message: str) -> None:
        super().__init__("TOOL_ARGUMENT_INVALID", message)


class ToolNotFound(ToolError):
    def __init__(self, name: str) -> None:
        super().__init__("TOOL_NOT_FOUND", f"Unknown tool: {name}")


class ToolDisabled(ToolError):
    def __init__(self, name: str) -> None:
        super().__init__("TOOL_DISABLED", f"Tool is disabled: {name}")


@dataclass(frozen=True, slots=True)
class ToolContext:
    db: AsyncSession
    user: User
    app_settings: Settings
    mode: OperatingMode
    autonomy_paused: bool
    run_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None


Handler = Callable[[ToolContext, BaseModel], Awaitable[dict[str, Any]]]


@dataclass(frozen=True, slots=True)
class ToolSpecification:
    name: str
    pack: str
    description: str
    level: Level
    input_model: type[BaseModel]
    handler: Handler
    mutating: bool = False
    requires_approval: bool = True
    timeout_seconds: float = 10.0

    @property
    def risk(self) -> str:
        return {
            0: "low",
            1: "low",
            2: "low",
            3: "medium",
            4: "high",
            5: "critical",
        }[int(self.level)]

    def json_schema(self) -> dict[str, Any]:
        return self.input_model.model_json_schema(mode="validation")


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    status: str  # ok | error | denied
    result: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
