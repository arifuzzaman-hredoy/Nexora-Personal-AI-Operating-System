# mypy: ignore-errors
"""Composed Phase 4 life router."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.life import domains
from app.modules.life.academic_extra import router as academic_router
from app.modules.life.career_extra import router as career_router
from app.modules.life.goals_extra import router as goals_router
from app.modules.life.health_extra import router as health_router
from app.modules.life.knowledge_extra import router as knowledge_router
from app.modules.life.personal import router as personal_router
from app.modules.life.productivity_extra import router as productivity_router
from app.modules.life.skills_extra import router as skills_router

life_router = APIRouter()

domains.register_all(life_router)

life_router.include_router(personal_router)
life_router.include_router(productivity_router)
life_router.include_router(academic_router)
life_router.include_router(skills_router)
life_router.include_router(career_router)
life_router.include_router(goals_router)
life_router.include_router(health_router)
life_router.include_router(knowledge_router)

# ---------------------------------------------------------------------------
# Route shadowing: FastAPI matches in registration order; ensure static routes
# win over dynamic ones within each domain router. Domains registered above
# register static + dynamic per domain; verify no generated dynamic route
# shadows a later static route within the same prefix.
# ---------------------------------------------------------------------------
