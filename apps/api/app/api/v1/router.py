"""API v1 router composition."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import ai, auth, settings, system

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(settings.router)
api_router.include_router(ai.router)
