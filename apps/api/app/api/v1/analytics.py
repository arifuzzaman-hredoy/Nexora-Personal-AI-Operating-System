# mypy: ignore-errors
"""Analytics & reporting API."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Query, Response

from app.api.deps import CurrentUser, DbSession
from app.modules.analytics import service

router = APIRouter(prefix="/analytics", tags=["analytics"])

REPORT_NAMES = sorted(service.REPORTS.keys()) + ["personal_overview"]  # noqa: RUF005


@router.get("/reports")
async def list_reports(user: CurrentUser) -> list[dict[str, str]]:
    return [{"name": name, "description": name.replace("_", " ")} for name in REPORT_NAMES]


@router.get("/overview")
async def overview(
    db: DbSession,
    user: CurrentUser,
    period_days: int = Query(30, ge=1, le=365),
    start: date | None = Query(None),
    end: date | None = Query(None),
) -> dict[str, Any]:
    return await service.overview_report(db, user, period_days=period_days, start=start, end=end)


@router.get("/productivity")
async def productivity(
    db: DbSession,
    user: CurrentUser,
    period_days: int = Query(30, ge=1, le=365),
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    return await service.productivity_report(
        db, user, period_days=period_days, start=start, end=end
    )


@router.get("/academic-progress")
async def academic(
    db: DbSession, user: CurrentUser, period_days: int = Query(30, ge=1, le=365)
) -> dict[str, Any]:
    return await service.academic_report(db, user, period_days=period_days)


@router.get("/learning-progress")
async def learning(
    db: DbSession, user: CurrentUser, period_days: int = Query(30, ge=1, le=365)
) -> dict[str, Any]:
    return await service.learning_report(db, user, period_days=period_days)


@router.get("/career-progress")
async def career(
    db: DbSession, user: CurrentUser, period_days: int = Query(30, ge=1, le=365)
) -> dict[str, Any]:
    return await service.career_report(db, user, period_days=period_days)


@router.get("/project-progress")
async def projects(
    db: DbSession, user: CurrentUser, period_days: int = Query(30, ge=1, le=365)
) -> dict[str, Any]:
    return await service.project_report(db, user, period_days=period_days)


@router.get("/financial-summary")
async def financial(
    db: DbSession,
    user: CurrentUser,
    period: str = Query("monthly", max_length=16),
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    return await service.finance_report(db, user, period=period, start=start, end=end)


@router.get("/fitness-summary")
async def fitness(
    db: DbSession, user: CurrentUser, period_days: int = Query(7, ge=1, le=365)
) -> dict[str, Any]:
    return await service.fitness_report(db, user, period_days=period_days)


@router.get("/goal-completion")
async def goals(
    db: DbSession, user: CurrentUser, period_days: int = Query(30, ge=1, le=365)
) -> dict[str, Any]:
    return await service.goal_report(db, user, period_days=period_days)


@router.get("/digital-ecosystem-status")
async def digital(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    return await service.digital_life_report(db, user)


@router.get("/ai-usage-cost")
async def ai_usage(
    db: DbSession,
    user: CurrentUser,
    period_days: int = Query(30, ge=1, le=365),
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    return await service.ai_usage_report(db, user, period_days=period_days, start=start, end=end)


@router.get("/extracurricular")
async def extracurricular(
    db: DbSession, user: CurrentUser, period_days: int = Query(90, ge=1, le=365)
) -> dict[str, Any]:
    return await service.extracurricular_report(db, user, period_days=period_days)


@router.get("/export")
async def export(
    db: DbSession,
    user: CurrentUser,
    report: str = Query("overview", max_length=60),
    format: str = Query("json", pattern="^(json|csv)$"),
    period_days: int = Query(30, ge=1, le=365),
) -> Response:
    """Export a report where appropriate. Data is recorded data only."""
    if report == "overview":
        payload = await service.overview_report(db, user, period_days=period_days)
    elif report in service.REPORTS:
        fn = service.REPORTS[report]
        if report == "financial_summary":
            payload = await fn(db, user, period="monthly")  # type: ignore[call-arg]
        elif report in {"personal_overview", "digital_ecosystem_status"}:
            payload = await fn(db, user)  # type: ignore[call-arg]
        else:
            payload = await fn(db, user, period_days=period_days)  # type: ignore[call-arg]
    else:
        payload = await service.overview_report(db, user, period_days=period_days)
    if format == "csv":
        return Response(
            content=service.export_csv(payload),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="nexora-{report}.csv"'},
        )
    return Response(
        content=service.export_json(payload),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="nexora-{report}.json"'},
    )
