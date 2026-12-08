# mypy: ignore-errors
"""Global search API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.modules.search.service import global_search

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
async def search(
    db: DbSession,
    user: CurrentUser,
    q: str = Query(..., min_length=1, max_length=500),
    domain: str | None = Query(None, max_length=60),
    include_sensitive: bool = Query(False),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return await global_search(
        db,
        user_id=user.id,
        q=q,
        domain=domain,
        include_sensitive=include_sensitive,
        limit=limit,
        offset=offset,
    )
