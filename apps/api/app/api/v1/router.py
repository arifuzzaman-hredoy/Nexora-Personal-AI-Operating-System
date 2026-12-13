"""API v1 router composition."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    ai,
    ai_automation,
    analytics,
    auth,
    computer,
    computer_agent,
    devices,
    integrations,
    memory,
    notifications,
    search,
    settings,
    system,
    telegram,
    voice,
    workflows,
)
from app.modules.life.router import life_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(memory.router)
api_router.include_router(settings.router)
api_router.include_router(ai.router)

# Phase 4 - life management + external ecosystem
api_router.include_router(life_router)
api_router.include_router(integrations.router)
api_router.include_router(notifications.router)
api_router.include_router(analytics.router)
api_router.include_router(search.router)
api_router.include_router(ai_automation.router)

# Phase 5 - computer control + autonomous execution
api_router.include_router(computer.router)
api_router.include_router(workflows.router)
api_router.include_router(workflows.proactive_alias_router)

# Phase 6 - multi-platform interfaces & production hardening
api_router.include_router(devices.router)
api_router.include_router(telegram.router)
api_router.include_router(voice.router)

# Mission 15 - Windows Local Agent (paired device task queue)
api_router.include_router(computer_agent.owner_router)
api_router.include_router(computer_agent.agent_router)
