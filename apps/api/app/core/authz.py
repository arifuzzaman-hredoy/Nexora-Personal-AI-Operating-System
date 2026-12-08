"""Authorization primitives: roles, operating modes, and permission levels.

The model is intentionally small but real: every mutating capability declares a
level (L0-L5) and a scope. Enforcement happens in code before any side effect.
Phase 2 uses roles + levels; Phase 3 wires the same context into the tool
registry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from app.core.errors import PermissionDenied


class Role(StrEnum):
    OWNER = "owner"
    VIEWER = "viewer"  # reserved; no endpoint grants it in v0.1


class OperatingMode(StrEnum):
    MANUAL = "manual"
    ASSISTED = "assisted"
    AUTONOMOUS = "autonomous"


class Level(IntEnum):
    OBSERVE = 0
    ANALYZE = 1
    PLAN = 2
    EXECUTE_APPROVED = 3
    EXECUTE_ROUTINE = 4
    HIGH_IMPACT = 5


# Highest level each mode may exercise without a human in the loop.
MODE_CEILING: dict[OperatingMode, Level] = {
    OperatingMode.MANUAL: Level.PLAN,
    OperatingMode.ASSISTED: Level.PLAN,
    OperatingMode.AUTONOMOUS: Level.EXECUTE_ROUTINE,
}

# Levels that always require explicit, hash-bound human approval.
ALWAYS_CONFIRMED: frozenset[Level] = frozenset({Level.HIGH_IMPACT, Level.EXECUTE_APPROVED})


@dataclass(frozen=True, slots=True)
class PermissionContext:
    user_id: str
    role: Role
    mode: OperatingMode
    scopes: frozenset[str] = field(default_factory=frozenset)

    def allows(
        self,
        level: Level,
        required_scopes: frozenset[str] = frozenset(),
        *,
        approved: bool = False,
        routine_grant: bool = False,
    ) -> bool:
        """Whether this context may exercise ``level``.

        - L0-L2 are always available to an owner (observation, analysis, planning).
        - L3 requires a validated, hash-bound approval token (``approved``).
        - L4 additionally requires an explicit standing grant AND autonomous mode.
        - L5 is never granted here; it needs the dedicated re-auth + confirmation
          path in the approval service.
        """
        if self.role is not Role.OWNER:
            return False
        if not required_scopes <= self.scopes:
            return False

        if level <= Level.PLAN:
            return True
        if level is Level.EXECUTE_APPROVED:
            return approved
        if level is Level.EXECUTE_ROUTINE:
            return approved or (self.mode is OperatingMode.AUTONOMOUS and routine_grant)
        return False

    def require(
        self,
        level: Level,
        required_scopes: frozenset[str] = frozenset(),
        *,
        approved: bool = False,
        routine_grant: bool = False,
    ) -> None:
        if not self.allows(
            level, required_scopes, approved=approved, routine_grant=routine_grant
        ):
            raise PermissionDenied(
                "This action is not permitted in the current mode",
                details={"level": int(level), "mode": self.mode.value},
            )


def assert_owner(role: str) -> Role:
    try:
        parsed = Role(role)
    except ValueError:
        raise PermissionDenied("Unknown role") from None
    if parsed is not Role.OWNER:
        raise PermissionDenied("Owner role required")
    return parsed
