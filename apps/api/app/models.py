"""Model registry.

Importing this module registers every mapped class with ``Base.metadata``.
Alembic and the application both import it, so no table is silently missing
from autogenerate or from the mapper configuration.
"""

from __future__ import annotations

from app.db.base import Base
from app.modules.audit.models import AuditLog
from app.modules.sessions.models import AuthSession
from app.modules.settings.models import UserSettings
from app.modules.users.models import User

__all__ = ["AuditLog", "AuthSession", "Base", "User", "UserSettings"]
