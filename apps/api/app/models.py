"""Model registry.

Importing this module registers every mapped class with ``Base.metadata``.
Alembic and the application both import it, so no table is silently missing
from autogenerate or from the mapper configuration.
"""

from __future__ import annotations

from app.db.base import Base
from app.modules.ai.models import (
    ActionProposal,
    AgentModelAssignment,
    AgentRun,
    AgentStep,
    AIModel,
    AIProvider,
    Approval,
    Conversation,
    LLMCall,
    Message,
    ModelBenchmark,
    ToolDefinition,
    ToolExecution,
    UsageDaily,
)
from app.modules.audit.models import AuditLog

# Phase 4 & 5 models (schemas: life, integrations, computer, workflow, proactive,
# notifications). Registered so Alembic + app share one metadata registry.
from app.modules.computer.models import AgentTask, ComputerProcessRun
from app.modules.devices.models import Device
from app.modules.integrations.models import (
    IntegrationConnection,
    IntegrationSyncRun,
    TelegramLink,
    TelegramLinkCode,
    TelegramProcessedUpdate,
)
from app.modules.life.models import *  # noqa: F403 - register all life tables
from app.modules.memory.models import (
    Document,
    DocumentChunk,
    MemoryConflict,
    MemoryItem,
    MemoryLink,
    MemoryVersion,
)
from app.modules.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
)
from app.modules.sessions.models import AuthSession
from app.modules.settings.models import UserSettings
from app.modules.users.models import User
from app.modules.workflows.models import (
    ProactiveSuggestion,
    ScheduledJob,
    WorkflowApproval,
    WorkflowDefinition,
    WorkflowExecution,
    WorkflowStepExecution,
)

__all__ = [  # noqa: RUF022
    "AIModel",
    "AIProvider",
    "ActionProposal",
    "AgentRun",
    "AgentStep",
    "Approval",
    "AuditLog",
    "AuthSession",
    "Base",
    "Conversation",
    "Document",
    "DocumentChunk",
    "LLMCall",
    "MemoryConflict",
    "MemoryItem",
    "MemoryLink",
    "MemoryVersion",
    "Message",
    "ToolDefinition",
    "ToolExecution",
    "UsageDaily",
    "User",
    "UserSettings",
    # Phase 4 & 5
    "AgentModelAssignment",
    "ComputerProcessRun",
    "AgentTask",
    "Device",
    "IntegrationConnection",
    "IntegrationSyncRun",
    "ModelBenchmark",
    "Notification",
    "NotificationDelivery",
    "NotificationPreference",
    "TelegramLink",
    "TelegramLinkCode",
    "TelegramProcessedUpdate",
    "ProactiveSuggestion",
    "ScheduledJob",
    "WorkflowApproval",
    "WorkflowDefinition",
    "WorkflowExecution",
    "WorkflowStepExecution",
]
