# mypy: ignore-errors
"""Cross-module analytics: accurate, source-grounded reports; nothing invented.

Every number is computed from recorded data with clear calculation definitions.
Time-period filters. Chart + table outputs. Export (JSON / CSV) where
appropriate. Missing data yields null / 0-with-note, never fabricated values.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.modules.life.models import (
    Achievement,
    Assignment,
    Certification,
    Exam,
    FinanceCategory,
    FinanceExpense,
    FinanceIncome,
    Goal,
    LearningSession,
    ParticipationHistory,
    Project,
    Result,
    SavingsGoal,
    Skill,
    Task,
    Volunteering,
)

PERIODS = ("day", "week", "month", "quarter", "year", "custom", "all")


def _period_range(period_days: int, start: date | None, end: date | None) -> tuple[date, date]:
    today = date.today()
    if start and end:
        return start, end
    if start:
        return start, today
    if end:
        return end - timedelta(days=period_days), end
    return today - timedelta(days=period_days), today


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _chart(
    labels: list[str], series: list[float], chart_type: str = "bar", name: str = "value"
) -> dict[str, Any]:
    return {"type": chart_type, "labels": labels, "series": [{"name": name, "data": series}]}


# ---------------------------------------------------------------------------
# Productivity
# ---------------------------------------------------------------------------


async def productivity_report(
    db: AsyncSession,
    user,
    *,
    period_days: int = 30,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    start_d, end_d = _period_range(period_days, start, end)
    start_dt = datetime(start_d.year, start_d.month, start_d.day, tzinfo=utcnow().tzinfo)
    end_dt = datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59, tzinfo=utcnow().tzinfo)
    tasks = list(
        (
            await db.scalars(select(Task).where(Task.user_id == user.id, Task.status != "deleted"))
        ).all()
    )
    created = [t for t in tasks if start_dt <= _aware(t.created_at) <= end_dt]
    completed = [
        t for t in tasks if t.completed_at and start_dt <= _aware(t.completed_at) <= end_dt
    ]
    open_tasks = [t for t in tasks if t.status not in {"done", "completed", "cancelled"}]
    overdue = [t for t in open_tasks if t.deadline and _aware(t.deadline) < utcnow()]
    by_priority: dict[str, int] = {}
    for task in tasks:
        by_priority[task.priority or "medium"] = by_priority.get(task.priority or "medium", 0) + 1
    table = {
        "created_in_period": len(created),
        "completed_in_period": len(completed),
        "open": len(open_tasks),
        "overdue": len(overdue),
        "subtasks": sum(1 for t in tasks if t.parent_id),
        "by_priority": by_priority,
    }
    return {
        "report": "productivity",
        "period": {"start": start_d.isoformat(), "end": end_d.isoformat(), "days": period_days},
        "calculation_definitions": {
            "created_in_period": "tasks created in period",
            "completed_in_period": "tasks with completed_at in period",
            "open": "tasks not in done/completed/cancelled",
            "overdue": "open tasks with deadline in the past",
            "completion_rate": "completed_in_period / created_in_period when created_in_period > 0",
        },
        "completion_rate": round(len(completed) / len(created), 3) if created else None,
        "table": table,
        "chart": _chart(
            list(by_priority.keys()), [float(v) for v in by_priority.values()], name="tasks"
        ),
    }


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=utcnow().tzinfo)


# ---------------------------------------------------------------------------
# Academic progress
# ---------------------------------------------------------------------------


async def academic_report(
    db: AsyncSession,
    user,
    *,
    period_days: int = 30,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    from app.modules.life.academic_extra import syllabus_completion

    syllabus = await syllabus_completion(db, user)
    results = list((await db.scalars(select(Result).where(Result.user_id == user.id))).all())
    start_d, end_d = _period_range(period_days, start, end)
    in_period = [r for r in results if start_d <= r.occurred_on <= end_d]
    percentages = [
        (_num(r.score) / _num(r.max_score) * 100) for r in results if _num(r.max_score) > 0
    ]
    percentages_period = [
        (_num(r.score) / _num(r.max_score) * 100) for r in in_period if _num(r.max_score) > 0
    ]
    exams = list(
        (
            await db.scalars(select(Exam).where(Exam.user_id == user.id, Exam.status != "deleted"))
        ).all()
    )
    assignments = list(
        (
            await db.scalars(
                select(Assignment).where(
                    Assignment.user_id == user.id, Assignment.status != "deleted"
                )
            )
        ).all()
    )
    open_assignments = [
        a for a in assignments if a.status not in {"done", "completed", "submitted"}
    ]
    return {
        "report": "academic_progress",
        "period": {"start": start_d.isoformat(), "end": end_d.isoformat()},
        "syllabus": syllabus,
        "results_total": len(results),
        "results_in_period": len(in_period),
        "avg_percentage_all_time": round(sum(percentages) / len(percentages), 2)
        if percentages
        else None,
        "avg_percentage_period": round(sum(percentages_period) / len(percentages_period), 2)
        if percentages_period
        else None,
        "exams_upcoming": sum(1 for e in exams if _aware(e.exam_date) >= utcnow()),
        "assignments_open": len(open_assignments),
        "assignments_overdue": sum(
            1 for a in open_assignments if a.deadline and _aware(a.deadline) < utcnow()
        ),
        "calculation_definitions": {
            "avg_percentage": "mean(score / max_score * 100) over recorded results with max_score > 0",  # noqa: E501
            "syllabus": "see syllabus_completion.calculation_definitions",
        },
        "chart": _chart(
            [r.title[:20] for r in results[-10:]],
            [
                round(_num(r.score) / _num(r.max_score) * 100, 1) if _num(r.max_score) else 0
                for r in results[-10:]
            ],
            name="percentage",
        ),
        "note": "Only recorded results; no grades or progress are invented.",
    }


# ---------------------------------------------------------------------------
# Learning / career / projects / finance / fitness / goals / digital / misc
# ---------------------------------------------------------------------------


async def learning_report(db: AsyncSession, user, *, period_days: int = 30) -> dict[str, Any]:
    start_dt = utcnow() - timedelta(days=period_days)
    sessions = list(
        (
            await db.scalars(
                select(LearningSession).where(
                    LearningSession.user_id == user.id, LearningSession.started_at >= start_dt
                )
            )
        ).all()
    )
    skills = list(
        (
            await db.scalars(
                select(Skill).where(Skill.user_id == user.id, Skill.status != "deleted")
            )
        ).all()
    )
    certs = list(
        (
            await db.scalars(
                select(Certification).where(
                    Certification.user_id == user.id, Certification.status != "deleted"
                )
            )
        ).all()
    )
    minutes = sum(s.duration_minutes or 0 for s in sessions)
    proficiency = [s.proficiency or 0 for s in skills]
    return {
        "report": "learning_progress",
        "period_days": period_days,
        "sessions": len(sessions),
        "minutes": minutes,
        "hours": round(minutes / 60, 2),
        "skills_total": len(skills),
        "proficiency_avg": round(sum(proficiency) / len(proficiency), 2) if proficiency else None,
        "certifications": len(certs),
        "calculation_definitions": {
            "hours": "sum(learning_sessions.duration_minutes)/60 in period"
        },
        "chart": _chart(
            [s.name[:20] for s in skills[:10]],
            [float(s.proficiency or 0) for s in skills[:10]],
            name="proficiency",
        ),
    }


async def career_report(db: AsyncSession, user, *, period_days: int = 30) -> dict[str, Any]:
    from app.modules.life.career_extra import application_tracking

    apps = await application_tracking(db, user)
    skills = list(
        (
            await db.scalars(
                select(Skill).where(Skill.user_id == user.id, Skill.status != "deleted")
            )
        ).all()
    )
    certs = list(
        (
            await db.scalars(
                select(Certification).where(
                    Certification.user_id == user.id, Certification.status != "deleted"
                )
            )
        ).all()
    )
    return {
        "report": "career_progress",
        "applications": apps,
        "skills_recorded": len(skills),
        "certifications_recorded": len(certs),
        "calculation_definitions": {"applications": "see application_tracking"},
        "note": "Only recorded data; no invented outcomes.",
    }


async def project_report(db: AsyncSession, user, *, period_days: int = 30) -> dict[str, Any]:
    projects = list(
        (
            await db.scalars(
                select(Project).where(Project.user_id == user.id, Project.status != "deleted")
            )
        ).all()
    )
    tasks = list(
        (
            await db.scalars(select(Task).where(Task.user_id == user.id, Task.status != "deleted"))
        ).all()
    )
    by_status: dict[str, int] = {}
    for project in projects:
        by_status[project.status] = by_status.get(project.status, 0) + 1
    progress_values = [(p.progress or 0) for p in projects]
    completed_tasks = sum(1 for t in tasks if t.status in {"done", "completed"})
    return {
        "report": "project_progress",
        "projects_total": len(projects),
        "by_status": by_status,
        "progress_avg": round(sum(progress_values) / len(progress_values), 1)
        if progress_values
        else None,
        "tasks_total": len(tasks),
        "tasks_completed": completed_tasks,
        "calculation_definitions": {"progress_avg": "mean(projects.progress); nothing inferred."},
        "chart": _chart(
            [p.name[:20] for p in projects[:10]],
            [float(p.progress or 0) for p in projects[:10]],
            name="progress",
        ),
    }


async def finance_report(
    db: AsyncSession,
    user,
    *,
    period: str = "monthly",
    period_days: int | None = None,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    if period_days is None:
        period_days = {"weekly": 7, "monthly": 30, "yearly": 365}.get(period, 30)
    start_d, end_d = _period_range(period_days, start, end)
    income_rows = list(
        (await db.scalars(select(FinanceIncome).where(FinanceIncome.user_id == user.id))).all()
    )
    expense_rows = list(
        (await db.scalars(select(FinanceExpense).where(FinanceExpense.user_id == user.id))).all()
    )
    income = sum((r.amount for r in income_rows if start_d <= r.occurred_on <= end_d), Decimal("0"))
    expenses = sum(
        (r.amount for r in expense_rows if start_d <= r.occurred_on <= end_d), Decimal("0")
    )
    category_rows = list(
        (
            await db.scalars(
                select(FinanceCategory).where(
                    FinanceCategory.user_id == user.id, FinanceCategory.status != "deleted"
                )
            )
        ).all()
    )
    category_names = {row.id: row.name for row in category_rows}
    categories: dict[str, Decimal] = {}
    for row in expense_rows:
        if start_d <= row.occurred_on <= end_d:
            key = category_names.get(row.category_id) or "uncategorized"
            categories[key] = categories.get(key, Decimal("0")) + row.amount
    savings = list(
        (
            await db.scalars(
                select(SavingsGoal).where(
                    SavingsGoal.user_id == user.id, SavingsGoal.status != "deleted"
                )
            )
        ).all()
    )
    return {
        "report": "financial_summary",
        "period": {"start": start_d.isoformat(), "end": end_d.isoformat(), "label": period},
        "income": float(income),
        "expenses": float(expenses),
        "net": float(income - expenses),
        "by_category": {name: float(amount) for name, amount in sorted(categories.items())},
        "savings_goals": [
            {"name": s.name, "current": float(s.current_amount), "target": float(s.target_amount)}
            for s in savings
        ],
        "calculation_definitions": {
            "income": "sum(finance_income.amount) in period",
            "expenses": "sum(finance_expenses.amount) in period",
            "net": "income - expenses",
        },
        "chart": _chart(
            ["income", "expenses", "net"],
            [float(income), float(expenses), float(income - expenses)],
            name="amount",
        ),
        "note": "Manual records only; no payments; no fabricated figures.",
    }


async def fitness_report(db: AsyncSession, user, *, period_days: int = 7) -> dict[str, Any]:
    try:
        from app.modules.life.health_extra import health_summary

        return {"report": "fitness_summary", **await health_summary(db, user, days=period_days)}
    except Exception as exc:
        return {
            "report": "fitness_summary",
            "status": "blocked",
            "reason": getattr(exc, "code", type(exc).__name__),
            "note": "Explicit health consent + recorded data required.",
        }


async def goal_report(db: AsyncSession, user, *, period_days: int = 30) -> dict[str, Any]:
    goals = list(
        (
            await db.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status != "deleted"))
        ).all()
    )
    total = len(goals)
    completed = sum(1 for g in goals if g.status == "done" or (g.progress or 0) >= 100)
    progress_avg = round(sum((g.progress or 0) for g in goals) / total, 1) if total else None
    by_domain: dict[str, int] = {}
    for goal in goals:
        by_domain[goal.domain or "personal"] = by_domain.get(goal.domain or "personal", 0) + 1
    return {
        "report": "goal_completion",
        "goals_total": total,
        "goals_completed": completed,
        "completion_rate": round(completed / total, 3) if total else None,
        "progress_avg": progress_avg,
        "by_domain": by_domain,
        "calculation_definitions": {"completion_rate": "goals done or progress=100 / total"},
        "chart": _chart(
            list(by_domain.keys()), [float(v) for v in by_domain.values()], name="goals"
        ),
    }


async def extracurricular_report(
    db: AsyncSession, user, *, period_days: int = 90
) -> dict[str, Any]:
    start = date.today() - timedelta(days=period_days)
    volunteering = list(
        (await db.scalars(select(Volunteering).where(Volunteering.user_id == user.id))).all()
    )
    participation = list(
        (
            await db.scalars(
                select(ParticipationHistory).where(ParticipationHistory.user_id == user.id)
            )
        ).all()
    )
    achievements = list(
        (
            await db.scalars(
                select(Achievement).where(
                    Achievement.user_id == user.id, Achievement.achieved_on >= start
                )
            )
        ).all()
    )
    hours = sum(_num(row.hours) for row in volunteering) + sum(
        _num(row.hours) for row in participation
    )
    return {
        "report": "extracurricular",
        "period_days": period_days,
        "participation_records": len(participation),
        "volunteering_records": len(volunteering),
        "hours_recorded": round(hours, 1),
        "achievements_in_period": len(achievements),
        "note": "Only recorded activity; no invented achievements.",
    }


async def digital_life_report(db: AsyncSession, user) -> dict[str, Any]:
    from app.modules.life.models import (
        AccountMetadata,
        Application,
        CloudResource,
        Device,
        DomainRecord,
        Server,
        Subscription,
        Website,
    )

    async def count(model) -> int:
        return int(
            await db.scalar(
                select(func.count())
                .select_from(model)
                .where(model.user_id == user.id, model.status != "deleted")
            )
            or 0
        )

    horizon = date.today() + timedelta(days=30)
    subs = list(
        (
            await db.scalars(
                select(Subscription).where(
                    Subscription.user_id == user.id, Subscription.status != "deleted"
                )
            )
        ).all()
    )
    renewals = [s for s in subs if s.next_renewal and s.next_renewal <= horizon]
    domains = list(
        (
            await db.scalars(
                select(DomainRecord).where(
                    DomainRecord.user_id == user.id, DomainRecord.status != "deleted"
                )
            )
        ).all()
    )
    domain_exp = [d for d in domains if d.expires_on and d.expires_on <= horizon]
    return {
        "report": "digital_ecosystem_status",
        "devices": await count(Device),
        "applications": await count(Application),
        "accounts_metadata": await count(AccountMetadata),
        "cloud_resources": await count(CloudResource),
        "domains": await count(DomainRecord),
        "websites": await count(Website),
        "servers": await count(Server),
        "subscriptions": await count(Subscription),
        "renewals_30d": [
            {"name": s.name, "next_renewal": s.next_renewal.isoformat() if s.next_renewal else None}
            for s in renewals
        ],
        "domain_expirations_30d": [
            {"domain": d.domain, "expires_on": d.expires_on.isoformat() if d.expires_on else None}
            for d in domain_exp
        ],
        "note": "Metadata only; no secrets stored; no external writes.",
    }


async def ai_usage_report(
    db: AsyncSession,
    user,
    *,
    period_days: int = 30,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    from app.modules.ai.models import UsageDaily

    start_d, end_d = _period_range(period_days, start, end)
    rows = list(
        (
            await db.scalars(
                select(UsageDaily).where(
                    UsageDaily.user_id == user.id,
                    UsageDaily.day >= start_d,
                    UsageDaily.day <= end_d,
                )
            )
        ).all()
    )
    total_calls = sum(r.calls or 0 for r in rows)
    prompt_tokens = sum(r.prompt_tokens or 0 for r in rows)
    completion_tokens = sum(r.completion_tokens or 0 for r in rows)
    cost = sum((r.cost_usd for r in rows), Decimal("0"))
    labels = [r.day.isoformat() for r in sorted(rows, key=lambda r: r.day)[-30:]]
    values = [float(r.cost_usd) for r in sorted(rows, key=lambda r: r.day)[-30:]]
    return {
        "report": "ai_usage_and_cost",
        "period": {"start": start_d.isoformat(), "end": end_d.isoformat()},
        "calls": total_calls,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "cost_usd": float(cost),
        "calculation_definitions": {
            "cost_usd": "sum(ai.usage_daily.cost_usd) in period; 0 when no calls recorded"
        },
        "chart": _chart(labels, values, name="cost_usd"),
        "table": {
            "calls": total_calls,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost_usd": float(cost),
        },
        "note": "Only recorded usage; unpriced models contribute 0 cost; no fabricated totals.",
    }


async def personal_report(db: AsyncSession, user) -> dict[str, Any]:
    from app.modules.life.models import DailyActivity, ImportantDate, LifeEvent, PersonalNote

    notes = int(
        await db.scalar(
            select(func.count())
            .select_from(PersonalNote)
            .where(PersonalNote.user_id == user.id, PersonalNote.status != "deleted")
        )
        or 0
    )
    events = int(
        await db.scalar(
            select(func.count())
            .select_from(LifeEvent)
            .where(LifeEvent.user_id == user.id, LifeEvent.status != "deleted")
        )
        or 0
    )
    activities = int(
        await db.scalar(
            select(func.count())
            .select_from(DailyActivity)
            .where(DailyActivity.user_id == user.id, DailyActivity.status != "deleted")
        )
        or 0
    )
    upcoming_dates = list(
        (
            await db.scalars(
                select(ImportantDate).where(
                    ImportantDate.user_id == user.id, ImportantDate.status != "deleted"
                )
            )
        ).all()
    )
    return {
        "report": "personal_overview",
        "notes": notes,
        "life_events": events,
        "daily_activities": activities,
        "important_dates_recorded": len(upcoming_dates),
    }


REPORTS = {
    "personal_overview": personal_report,
    "productivity": productivity_report,
    "academic_progress": academic_report,
    "learning_progress": learning_report,
    "career_progress": career_report,
    "project_progress": project_report,
    "financial_summary": finance_report,
    "fitness_summary": fitness_report,
    "goal_completion": goal_report,
    "extracurricular": extracurricular_report,
    "digital_ecosystem_status": digital_life_report,
    "ai_usage_and_cost": ai_usage_report,
}


async def overview_report(
    db: AsyncSession,
    user,
    *,
    period_days: int = 30,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    productivity = await productivity_report(
        db, user, period_days=period_days, start=start, end=end
    )
    academic = await academic_report(db, user, period_days=period_days, start=start, end=end)
    learning = await learning_report(db, user, period_days=period_days)
    career = await career_report(db, user, period_days=period_days)
    projects = await project_report(db, user, period_days=period_days)
    finance = await finance_report(db, user, period_days=period_days, start=start, end=end)
    goals = await goal_report(db, user, period_days=period_days)
    digital = await digital_life_report(db, user)
    ai = await ai_usage_report(db, user, period_days=period_days, start=start, end=end)
    personal = await personal_report(db, user)
    return {
        "report": "personal_overview",
        "period_days": period_days,
        "period": {
            "start": (start or date.today() - timedelta(days=period_days)).isoformat(),
            "end": (end or date.today()).isoformat(),
        },
        "sections": {
            "personal": personal,
            "productivity": productivity,
            "academic": academic,
            "learning": learning,
            "career": career,
            "projects": projects,
            "finance": finance,
            "goals": goals,
            "digital_life": digital,
            "ai_usage_and_cost": ai,
        },
        "note": "All figures come from recorded data; missing data is null/0, never fabricated.",
    }


def export_json(report: dict[str, Any]) -> str:
    import json

    return json.dumps(report, indent=2, ensure_ascii=False, default=str)


def export_csv(report: dict[str, Any]) -> str:
    """Flatten scalar key/value pairs + first table/chart into CSV."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["key", "value"])

    def walk(prefix: str, value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                walk(f"{prefix}.{key}" if prefix else str(key), item)
        elif isinstance(value, list):
            writer.writerow([prefix, f"list[{len(value)}]"])
        elif value is None:
            writer.writerow([prefix, ""])
        else:
            writer.writerow([prefix, str(value)])

    walk("", report)
    return buffer.getvalue()
