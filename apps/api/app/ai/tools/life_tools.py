# mypy: ignore-errors
"""Phase 4 life-management orchestrator tools.

All Phase 4 capabilities integrate through the existing Master Orchestrator +
central tool registry; no independent LLM loops. Mutating tools are
approval-gated proposals. Retrieved memory + recorded content are untrusted;
nothing retrieved can grant permissions or bypass approvals. Sensitive domains
(health, finance, relationships, personal sensitive) are scoped to the owner;
no cross-domain exposure; nothing is invented.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select

from app.ai.tools.base import ToolContext, ToolError
from app.core.authz import Level
from app.db.base import utcnow
from app.modules.life.models import (
    Assignment,
    Course,
    Exam,
    Goal,
    KnowledgeDocument,
    PersonalProfile,
    Project,
    ProjectMilestone,
    Reminder,
    Skill,
    Task,
)

MUTATE_LEVEL = Level.EXECUTE_APPROVED


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Personal
# ---------------------------------------------------------------------------


async def personal_get_profile(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    row = await ctx.db.scalar(select(PersonalProfile).where(PersonalProfile.user_id == ctx.user.id))
    if row is None:
        return {"exists": False}
    return {
        "exists": True,
        "full_name": row.full_name,
        "preferred_name": row.preferred_name,
        "occupation": row.occupation,
        "location": row.location,
        "sensitivity": row.sensitivity,
        "note": "recorded profile; untrusted content; sensitive details excluded",
    }


class _PersonalSearch(_Base):
    query: str = Field(..., min_length=1, max_length=300)


async def personal_search(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _PersonalSearch.model_validate(raw.model_dump())
    needle = f"%{args.query.strip()}%"
    from app.modules.life.models import PersonalNote

    rows = list(
        (
            await ctx.db.scalars(
                select(PersonalNote)
                .where(
                    PersonalNote.user_id == ctx.user.id,
                    PersonalNote.status != "deleted",
                    PersonalNote.sensitivity != "sensitive",
                    or_(PersonalNote.title.ilike(needle), PersonalNote.content.ilike(needle)),
                )
                .limit(20)
            )
        ).all()
    )
    return {
        "count": len(rows),
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "excerpt": (row.content or "")[:300],
                "untrusted": True,
            }
            for row in rows
        ],
    }


# ---------------------------------------------------------------------------
# Productivity
# ---------------------------------------------------------------------------


class _TaskList(_Base):
    status: str | None = Field(None, max_length=32)
    project_id: uuid.UUID | None = None
    limit: int = Field(20, ge=1, le=50)


async def productivity_list_tasks(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _TaskList.model_validate(raw.model_dump())
    stmt = select(Task).where(Task.user_id == ctx.user.id, Task.status != "deleted")
    if args.status:
        stmt = stmt.where(Task.status == args.status)
    if args.project_id:
        stmt = stmt.where(Task.project_id == args.project_id)
    stmt = stmt.order_by(Task.deadline.asc().nulls_last()).limit(args.limit)
    rows = list((await ctx.db.scalars(stmt)).all())
    return {
        "count": len(rows),
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "status": row.status,
                "priority": row.priority,
                "deadline": row.deadline.isoformat() if row.deadline else None,
                "project_id": str(row.project_id) if row.project_id else None,
                "progress": row.progress,
            }
            for row in rows
        ],
    }


async def _productivity_extra_call(
    fn_name: str, ctx: ToolContext, args: dict[str, Any]
) -> dict[str, Any]:
    from app.modules.life import productivity_extra

    fn = getattr(productivity_extra, fn_name)
    return await fn(ctx.db, ctx.user, **args) if fn_name != "today" else await fn(ctx.db, ctx.user)


async def productivity_today(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.productivity_extra import today

    return await today(ctx.db, ctx.user)


async def productivity_overdue(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.productivity_extra import overdue

    return {"items": await overdue(ctx.db, ctx.user)}


class _Upcoming(_Base):
    days: int = Field(7, ge=1, le=90)


async def productivity_upcoming(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.productivity_extra import upcoming

    args = _Upcoming.model_validate(raw.model_dump())
    return {"items": await upcoming(ctx.db, ctx.user, days=args.days)}


class _Weekly(_Base):
    week_start: str | None = Field(None, max_length=32)


async def productivity_weekly_report(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.productivity_extra import weekly_report

    args = _Weekly.model_validate(raw.model_dump())
    week_start = None
    if args.week_start:
        from datetime import date

        week_start = date.fromisoformat(args.week_start)
    return await weekly_report(ctx.db, ctx.user, week_start=week_start)


class _TaskCreate(_Base):
    title: str = Field(..., min_length=1, max_length=500)
    description: str = Field("", max_length=4000)
    priority: str = Field("medium", max_length=16)
    deadline: datetime | None = None
    project_id: uuid.UUID | None = None
    recurrence: str = Field("none", max_length=16)
    estimated_minutes: int = Field(0, ge=0)


async def productivity_create_task(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _TaskCreate.model_validate(raw.model_dump())
    task = Task(
        user_id=ctx.user.id,
        title=args.title.strip(),
        description=args.description,
        priority=args.priority,
        deadline=args.deadline,
        project_id=args.project_id,
        recurrence=args.recurrence,
        estimated_minutes=args.estimated_minutes,
        source="orchestrator",
    )
    ctx.db.add(task)
    await ctx.db.flush()
    from app.modules.life.base import audit_life

    await audit_life(
        ctx.db,
        ctx.user.id,
        "productivity.task.created",
        "task",
        str(task.id),
        meta={"via": "orchestrator"},
        actor_type="agent",
    )
    return {"id": str(task.id), "title": task.title, "status": task.status}


class _TaskComplete(_Base):
    task_id: uuid.UUID


async def productivity_complete_task(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.productivity_extra import complete_task

    args = _TaskComplete.model_validate(raw.model_dump())
    return await complete_task(args.task_id, ctx.db, ctx.user, _csrf=None)  # type: ignore[arg-type]


class _ReminderAdd(_Base):
    title: str = Field(..., min_length=1, max_length=300)
    remind_at: datetime
    body: str = Field("", max_length=2000)
    repeat: str = Field("none", max_length=16)


async def productivity_add_reminder(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _ReminderAdd.model_validate(raw.model_dump())
    reminder = Reminder(
        user_id=ctx.user.id,
        title=args.title,
        remind_at=args.remind_at,
        body=args.body,
        repeat=args.repeat,
    )
    ctx.db.add(reminder)
    await ctx.db.flush()
    return {"id": str(reminder.id), "remind_at": reminder.remind_at.isoformat()}


# ---------------------------------------------------------------------------
# Academics
# ---------------------------------------------------------------------------


async def academics_list_courses(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    rows = list(
        (
            await ctx.db.scalars(
                select(Course).where(Course.user_id == ctx.user.id, Course.status != "deleted")
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "name": row.name,
                "code": row.code,
                "term": row.term,
                "instructor": row.instructor,
            }
            for row in rows
        ]
    }


class _ExamWindow(_Base):
    days: int = Field(30, ge=1, le=365)


async def academics_list_exams(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _ExamWindow.model_validate(raw.model_dump())
    now = utcnow()
    until = now + timedelta(days=args.days)
    rows = list(
        (
            await ctx.db.scalars(
                select(Exam)
                .where(
                    Exam.user_id == ctx.user.id,
                    Exam.status != "deleted",
                    Exam.exam_date >= now,
                    Exam.exam_date <= until,
                )
                .order_by(Exam.exam_date.asc())
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "exam_date": row.exam_date.isoformat(),
                "course_id": str(row.course_id) if row.course_id else None,
                "syllabus": (row.syllabus or "")[:500],
            }
            for row in rows
        ]
    }


async def academics_list_assignments(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    rows = list(
        (
            await ctx.db.scalars(
                select(Assignment)
                .where(
                    Assignment.user_id == ctx.user.id,
                    Assignment.status != "deleted",
                    Assignment.status.notin_(["done", "completed", "submitted"]),
                )
                .order_by(Assignment.deadline.asc().nulls_last())
                .limit(50)
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "deadline": row.deadline.isoformat() if row.deadline else None,
                "status": row.status,
            }
            for row in rows
        ]
    }


async def academics_syllabus_completion(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.academic_extra import syllabus_completion

    return await syllabus_completion(ctx.db, ctx.user)


async def academics_weak_topics(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.academic_extra import weak_topics

    return {"items": await weak_topics(ctx.db, ctx.user, limit=20)}


async def academics_recommend_revision(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.academic_extra import recommend_revision

    return {"items": await recommend_revision(ctx.db, ctx.user, limit=10)}


class _StudyPlan(_Base):
    days: int = Field(7, ge=1, le=60)
    hours_per_day: float = Field(2, ge=0.5, le=12)
    title: str | None = Field(None, max_length=300)


async def academics_generate_study_plan(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.academic_extra import generate_study_plan

    args = _StudyPlan.model_validate(raw.model_dump())
    payload = args.model_dump(exclude_none=True)
    return await generate_study_plan(payload, ctx.db, ctx.user, _csrf=None)  # type: ignore[arg-type]


class _Explain(_Base):
    topic: str = Field(..., min_length=1, max_length=300)
    level: str = Field("intermediate", max_length=32)


async def academics_explain_topic(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    """Gather recorded context + an explanation scaffold; synthesis by orchestrator."""
    args = _Explain.model_validate(raw.model_dump())
    needle = f"%{args.topic.strip()}%"
    from app.modules.life.models import AcademicNote, Topic

    topic_row = (
        await ctx.db.scalar(
            select(Topic).where(Topic.user_id == ctx.user.id, Topic.title.ilike(needle)).limit(1)
        )
        if hasattr(select(Topic), "limit")
        else None
    )
    notes = list(
        (
            await ctx.db.scalars(
                select(AcademicNote)
                .where(
                    AcademicNote.user_id == ctx.user.id,
                    or_(AcademicNote.title.ilike(needle), AcademicNote.content.ilike(needle)),
                )
                .limit(5)
            )
        ).all()
    )
    recorded_context = [
        {"title": note.title, "excerpt": (note.content or "")[:800], "untrusted": True}
        for note in notes
    ]
    if topic_row is not None:
        recorded_context.insert(
            0,
            {
                "title": topic_row.title,
                "confidence": topic_row.confidence,
                "difficulty": topic_row.difficulty,
                "untrusted": True,
            },
        )
    return {
        "topic": args.topic,
        "level": args.level,
        "recorded_context": recorded_context,
        "suggested_outline": [
            f"What is {args.topic}?",
            "Core concepts",
            "Step-by-step explanation",
            "Worked example",
            "Common misconceptions",
            "Practice question",
        ],
        "note": "Explanation content itself is generated by the orchestrator from general knowledge + recorded notes; nothing is invented about the user's own progress.",  # noqa: E501
    }


class _ExamPrep(_Base):
    exam_id: uuid.UUID
    extra_notes: str = Field("", max_length=4000)


async def academics_exam_prep(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.academic_extra import ExamPrepRequest, exam_prep_report

    args = _ExamPrep.model_validate(raw.model_dump())
    return await exam_prep_report(
        args.exam_id, ExamPrepRequest(extra_notes=args.extra_notes), ctx.db, ctx.user
    )


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------


async def skills_list(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    rows = list(
        (
            await ctx.db.scalars(
                select(Skill).where(Skill.user_id == ctx.user.id, Skill.status != "deleted")
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "name": row.name,
                "proficiency": row.proficiency,
                "target_proficiency": row.target_proficiency,
            }
            for row in rows
        ]
    }


async def skills_gaps(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.skills_extra import identify_gaps

    return {"items": await identify_gaps(ctx.db, ctx.user)}


async def skills_recommend_next(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.skills_extra import recommend_next

    return {"items": await recommend_next(ctx.db, ctx.user, limit=10)}


class _Roadmap(_Base):
    skill_id: uuid.UUID | None = None
    skill_name: str | None = Field(None, max_length=300)
    horizon_weeks: int = Field(12, ge=1, le=104)


async def skills_generate_roadmap(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.skills_extra import generate_roadmap

    args = _Roadmap.model_validate(raw.model_dump())
    payload = {
        k: str(v) if isinstance(v, uuid.UUID) else v
        for k, v in args.model_dump(exclude_none=True).items()
    }
    return await generate_roadmap(payload, ctx.db, ctx.user, _csrf=None)  # type: ignore[arg-type]


async def skills_practical_progress(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.skills_extra import practical_progress

    return await practical_progress(ctx.db, ctx.user)


# ---------------------------------------------------------------------------
# Career
# ---------------------------------------------------------------------------


class _ResumeAnalyze(_Base):
    resume_id: uuid.UUID


async def career_analyze_resume(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.career_extra import analyze_resume

    args = _ResumeAnalyze.model_validate(raw.model_dump())
    return await analyze_resume(args.resume_id, ctx.db, ctx.user, _csrf=None)  # type: ignore[arg-type]


class _JobMatch(_Base):
    job_description_id: uuid.UUID


async def career_match_job(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.career_extra import match_job

    args = _JobMatch.model_validate(raw.model_dump())
    return await match_job(args.job_description_id, ctx.db, ctx.user, _csrf=None)  # type: ignore[arg-type]


async def career_gap_analysis(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.career_extra import gap_analysis

    args = _JobMatch.model_validate(raw.model_dump())
    return await gap_analysis(args.job_description_id, ctx.db, ctx.user, _csrf=None)  # type: ignore[arg-type]


class _InterviewPrep(_Base):
    interview_id: uuid.UUID


async def career_prepare_interview(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.career_extra import prepare_interview

    args = _InterviewPrep.model_validate(raw.model_dump())
    return await prepare_interview(args.interview_id, ctx.db, ctx.user, _csrf=None)  # type: ignore[arg-type]


async def career_application_tracking(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.career_extra import application_tracking

    return await application_tracking(ctx.db, ctx.user)


async def career_progress(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.career_extra import career_progress

    return await career_progress(ctx.db, ctx.user)


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


async def projects_list(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    rows = list(
        (
            await ctx.db.scalars(
                select(Project).where(Project.user_id == ctx.user.id, Project.status != "deleted")
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "name": row.name,
                "status": row.status,
                "progress": row.progress,
                "target_date": row.target_date.isoformat() if row.target_date else None,
            }
            for row in rows
        ]
    }


async def projects_overdue(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    today = utcnow().date()
    projects = list(
        (
            await ctx.db.scalars(
                select(Project).where(Project.user_id == ctx.user.id, Project.status != "deleted")
            )
        ).all()
    )
    projects = [
        p
        for p in projects
        if p.target_date
        and p.target_date < today
        and p.status not in {"done", "completed"}
        and (p.progress or 0) < 100
    ]
    milestones = list(
        (
            await ctx.db.scalars(
                select(ProjectMilestone).where(
                    ProjectMilestone.user_id == ctx.user.id,
                    ProjectMilestone.status != "deleted",
                    ProjectMilestone.target_date.isnot(None),
                )
            )
        ).all()
    )
    overdue_milestones = [
        m for m in milestones if m.target_date and m.target_date < today and not m.completed_at
    ]
    return {
        "overdue_projects": [
            {
                "id": str(p.id),
                "name": p.name,
                "target_date": p.target_date.isoformat() if p.target_date else None,
            }
            for p in projects
        ],
        "overdue_milestones": [
            {
                "id": str(m.id),
                "title": m.title,
                "target_date": m.target_date.isoformat() if m.target_date else None,
                "project_id": str(m.project_id),
            }
            for m in overdue_milestones
        ],
    }


# ---------------------------------------------------------------------------
# Health (sensitive; restricted; no medical conclusions)
# ---------------------------------------------------------------------------


class _HealthSummary(_Base):
    days: int = Field(7, ge=1, le=365)


async def health_summary_tool(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    from app.modules.life.health_extra import health_summary

    args = _HealthSummary.model_validate(raw.model_dump())
    try:
        return await health_summary(ctx.db, ctx.user, days=args.days)
    except Exception as exc:
        code = getattr(exc, "code", "")
        if code == "HEALTH_CONSENT_REQUIRED":
            raise ToolError(
                "HEALTH_CONSENT_REQUIRED", "Explicit health consent is required"
            ) from exc
        raise


async def health_consent_status(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.health_extra import get_consent

    return await get_consent(ctx.db, ctx.user)


# ---------------------------------------------------------------------------
# Relationships / Finance / Extracurricular / Goals / Knowledge / Digital
# ---------------------------------------------------------------------------


async def relationships_upcoming(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.models import CommunicationReminder, RelationshipEvent

    now = utcnow()
    until = now + timedelta(days=14)
    events = list(
        (
            await ctx.db.scalars(
                select(RelationshipEvent)
                .where(
                    RelationshipEvent.user_id == ctx.user.id,
                    RelationshipEvent.status != "deleted",
                    RelationshipEvent.event_date >= now,
                    RelationshipEvent.event_date <= until,
                )
                .order_by(RelationshipEvent.event_date.asc())
            )
        ).all()
    )
    reminders = list(
        (
            await ctx.db.scalars(
                select(CommunicationReminder)
                .where(
                    CommunicationReminder.user_id == ctx.user.id,
                    CommunicationReminder.status != "deleted",
                    CommunicationReminder.remind_at >= now,
                    CommunicationReminder.remind_at <= until,
                )
                .order_by(CommunicationReminder.remind_at.asc())
            )
        ).all()
    )
    return {
        "events": [{"title": e.title, "event_date": e.event_date.isoformat()} for e in events],
        "reminders": [{"title": r.title, "remind_at": r.remind_at.isoformat()} for r in reminders],
        "note": "Relationship content is private; no private communications are read or sent.",
    }


async def finance_monthly_summary(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.analytics.service import finance_report

    return await finance_report(ctx.db, ctx.user, period="monthly")


async def extracurricular_report(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.analytics.service import extracurricular_report as _report

    return await _report(ctx.db, ctx.user)


async def goals_list(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    rows = list(
        (
            await ctx.db.scalars(
                select(Goal).where(Goal.user_id == ctx.user.id, Goal.status != "deleted")
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "progress": row.progress,
                "status": row.status,
                "domain": row.domain,
            }
            for row in rows
        ]
    }


async def goals_inconsistencies(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.goals_extra import identify_inconsistencies

    return {"items": await identify_inconsistencies(ctx.db, ctx.user)}


async def goals_next_actions(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.goals_extra import realistic_next_actions

    return {"items": await realistic_next_actions(ctx.db, ctx.user, limit=10)}


class _KnowledgeSearch(_Base):
    query: str = Field(..., min_length=1, max_length=500)
    limit: int = Field(10, ge=1, le=50)


async def knowledge_search_tool(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _KnowledgeSearch.model_validate(raw.model_dump())
    needle = f"%{args.query.strip()}%"
    rows = list(
        (
            await ctx.db.scalars(
                select(KnowledgeDocument)
                .where(
                    KnowledgeDocument.user_id == ctx.user.id,
                    KnowledgeDocument.status != "deleted",
                    or_(
                        KnowledgeDocument.title.ilike(needle),
                        KnowledgeDocument.content.ilike(needle),
                        KnowledgeDocument.summary.ilike(needle),
                    ),
                )
                .limit(args.limit)
            )
        ).all()
    )
    return {
        "count": len(rows),
        "items": [
            {
                "id": str(row.id),
                "title": row.title,
                "excerpt": (row.content or row.summary or "")[:400],
                "untrusted": True,
            }
            for row in rows
        ],
    }


async def digital_life_renewals(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.life.models import DomainRecord, Subscription

    horizon = (utcnow() + timedelta(days=30)).date()
    subs = list(
        (
            await ctx.db.scalars(
                select(Subscription).where(
                    Subscription.user_id == ctx.user.id,
                    Subscription.status != "deleted",
                    Subscription.next_renewal.isnot(None),
                    Subscription.next_renewal <= horizon,
                )
            )
        ).all()
    )
    domains = list(
        (
            await ctx.db.scalars(
                select(DomainRecord).where(
                    DomainRecord.user_id == ctx.user.id,
                    DomainRecord.status != "deleted",
                    DomainRecord.expires_on.isnot(None),
                    DomainRecord.expires_on <= horizon,
                )
            )
        ).all()
    )
    return {
        "subscription_renewals": [
            {
                "name": s.name,
                "next_renewal": s.next_renewal.isoformat() if s.next_renewal else None,
                "amount": float(s.amount),
            }
            for s in subs
        ],
        "domain_expirations": [
            {"domain": d.domain, "expires_on": d.expires_on.isoformat() if d.expires_on else None}
            for d in domains
        ],
        "note": "No external writes; no paid actions; renewal *dates* only.",
    }


# ---------------------------------------------------------------------------
# Cross-domain
# ---------------------------------------------------------------------------


async def analytics_overview(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    from app.modules.analytics.service import overview_report

    return await overview_report(ctx.db, ctx.user, period_days=30)


class _PrepareWeek(_Base):
    days: int = Field(7, ge=1, le=14)


async def life_prepare_week(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    """Cross-domain weekly planning: deadlines + tasks + schedule + conflicts.

    Produces a proposed schedule + conflicts for approval. NOTHING is executed;
    adding tasks/calendar events requires explicit approval proposals.
    """
    args = _PrepareWeek.model_validate(raw.model_dump())
    db = ctx.db
    user_id = ctx.user.id
    now = utcnow()
    until = now + timedelta(days=args.days)
    today = now.date()
    week_end = today + timedelta(days=args.days)

    open_tasks = list(
        (
            await db.scalars(
                select(Task)
                .where(
                    Task.user_id == user_id,
                    Task.status != "deleted",
                    Task.status.notin_(["done", "completed", "cancelled"]),
                )
                .limit(100)
            )
        ).all()
    )
    tasks_due = [t for t in open_tasks if t.deadline and t.deadline <= until]
    overdue = [t for t in open_tasks if t.deadline and t.deadline < now]
    academic_exams = list(
        (
            await db.scalars(
                select(Exam).where(
                    Exam.user_id == user_id,
                    Exam.status != "deleted",
                    Exam.exam_date >= now,
                    Exam.exam_date <= until,
                )
            )
        ).all()
    )
    academic_assignments = list(
        (
            await db.scalars(
                select(Assignment).where(
                    Assignment.user_id == user_id,
                    Assignment.status != "deleted",
                    Assignment.deadline.isnot(None),
                    Assignment.deadline <= until,
                    Assignment.status.notin_(["done", "completed", "submitted"]),
                )
            )
        ).all()
    )
    projects = list(
        (
            await db.scalars(
                select(Project).where(Project.user_id == user_id, Project.status != "deleted")
            )
        ).all()
    )
    project_deadlines = [
        p
        for p in projects
        if p.target_date and p.target_date <= week_end and p.status not in {"done", "completed"}
    ]
    milestones = list(
        (
            await db.scalars(
                select(ProjectMilestone).where(
                    ProjectMilestone.user_id == user_id,
                    ProjectMilestone.status != "deleted",
                    ProjectMilestone.target_date.isnot(None),
                    ProjectMilestone.target_date <= week_end,
                    ProjectMilestone.completed_at.is_(None),
                )
            )
        ).all()
    )

    # Calendar availability: use integration if connected; honestly report otherwise.
    calendar_events: list[dict[str, Any]] = []
    calendar_available = False
    calendar_note = (
        "no calendar integration connected; availability based on recorded schedules only"
    )
    try:
        from app.modules.integrations.service import get_connected_for_provider

        calendar_connection = await get_connected_for_provider(
            db, user_id=user_id, provider="google_calendar"
        )
        if calendar_connection is not None and calendar_connection.status == "connected":
            calendar_available = True
            calendar_note = "calendar connected; live reads require verified adapter; suggestions remain proposals"  # noqa: E501
    except Exception:  # noqa: S110
        pass

    # Build a simple proposed schedule: one block per pressing item per day.
    proposed: list[dict[str, Any]] = []
    day_cursor = today  # noqa: F841
    pressing = sorted(
        [
            *[
                {"title": t.title, "due": t.deadline, "source": "task", "id": str(t.id)}
                for t in tasks_due
            ],
            *[
                {"title": e.title, "due": e.exam_date, "source": "exam", "id": str(e.id)}
                for e in academic_exams
            ],
            *[
                {"title": a.title, "due": a.deadline, "source": "assignment", "id": str(a.id)}
                for a in academic_assignments
            ],
            *[
                {
                    "title": m.title,
                    "due": datetime(
                        m.target_date.year,
                        m.target_date.month,
                        m.target_date.day,
                        tzinfo=utcnow().tzinfo,
                    )
                    if m.target_date
                    else None,
                    "source": "milestone",
                    "id": str(m.id),
                }
                for m in milestones
            ],
        ],
        key=lambda item: item["due"] or until,
    )
    per_day: dict[str, int] = {}
    for item in pressing:
        due_date = item["due"].date() if isinstance(item["due"], datetime) else today
        due_date = max(due_date, today)
        due_date = min(due_date, week_end - timedelta(days=1)) if week_end > today else due_date
        scheduled_day = max(today, due_date - timedelta(days=1))
        key = scheduled_day.isoformat()
        per_day[key] = per_day.get(key, 0) + 1
        proposed.append(
            {
                "day": key,
                "duration_minutes": 45,
                "focus": item["title"],
                "kind": item["source"],
                "source_id": item["id"],
                "reason": "recorded deadline; suggested preparation",
            }
        )
    _ = per_day

    conflicts = []
    dated = sorted([t for t in open_tasks if t.deadline], key=lambda t: t.deadline or until)
    for first, second in zip(dated, dated[1:]):  # noqa: B905,RUF007
        if (
            first.deadline
            and second.deadline
            and second.deadline - first.deadline < timedelta(minutes=30)
        ):
            conflicts.append(
                {
                    "kind": "deadline_cluster",
                    "a": {
                        "id": str(first.id),
                        "title": first.title,
                        "deadline": first.deadline.isoformat(),
                    },
                    "b": {
                        "id": str(second.id),
                        "title": second.title,
                        "deadline": second.deadline.isoformat(),
                    },
                    "message": "Two recorded deadlines fall close together.",
                }
            )

    return {
        "horizon_days": args.days,
        "academic_deadlines": {
            "exams": [
                {"id": str(e.id), "title": e.title, "exam_date": e.exam_date.isoformat()}
                for e in academic_exams
            ],
            "assignments": [
                {
                    "id": str(a.id),
                    "title": a.title,
                    "deadline": a.deadline.isoformat() if a.deadline else None,
                }
                for a in academic_assignments
            ],
        },
        "project_deadlines": {
            "projects": [
                {
                    "id": str(p.id),
                    "name": p.name,
                    "target_date": p.target_date.isoformat() if p.target_date else None,
                }
                for p in project_deadlines
            ],
            "milestones": [
                {
                    "id": str(m.id),
                    "title": m.title,
                    "target_date": m.target_date.isoformat() if m.target_date else None,
                }
                for m in milestones
            ],
        },
        "existing_tasks": {
            "open": len(open_tasks),
            "due_in_window": len(tasks_due),
            "overdue": [
                {
                    "id": str(t.id),
                    "title": t.title,
                    "deadline": t.deadline.isoformat() if t.deadline else None,
                }
                for t in overdue[:20]
            ],
        },
        "calendar": {
            "available": calendar_available,
            "events": calendar_events,
            "note": calendar_note,
        },
        "proposed_schedule": proposed[:50],
        "conflicts": conflicts[:20],
        "approval_required_to_execute": True,
        "suggested_mutations": [
            {
                "tool": "productivity.create_task",
                "args": {"title": item["focus"], "deadline": None, "source": "prepare_week"},
                "note": "requires explicit approval",
            }
            for item in proposed[:5]
        ],
        "note": "Proposal only. No tasks or calendar events are created without explicit approval.",
    }


LIFE_TOOLS: list[tuple[str, str, str, Level, type[BaseModel], Any, bool]] = [
    (
        "personal.get_profile",
        "personal",
        "Read the owner's recorded personal profile (non-sensitive fields).",
        Level.OBSERVE,
        _Base,
        personal_get_profile,
        False,
    ),
    (
        "personal.search",
        "personal",
        "Search owner personal notes (non-sensitive).",
        Level.OBSERVE,
        _PersonalSearch,
        personal_search,
        False,
    ),
    (
        "productivity.list_tasks",
        "productivity",
        "List tasks; filters status/project.",
        Level.OBSERVE,
        _TaskList,
        productivity_list_tasks,
        False,
    ),
    (
        "productivity.today",
        "productivity",
        "Today dashboard: due, scheduled, completed, reminders.",
        Level.OBSERVE,
        _Base,
        productivity_today,
        False,
    ),
    (
        "productivity.overdue",
        "productivity",
        "Overdue open tasks.",
        Level.OBSERVE,
        _Base,
        productivity_overdue,
        False,
    ),
    (
        "productivity.upcoming",
        "productivity",
        "Upcoming deadlines in N days.",
        Level.OBSERVE,
        _Upcoming,
        productivity_upcoming,
        False,
    ),
    (
        "productivity.weekly_report",
        "productivity",
        "Weekly productivity report + completion statistics.",
        Level.OBSERVE,
        _Weekly,
        productivity_weekly_report,
        False,
    ),
    (
        "productivity.create_task",
        "productivity",
        "Create a task (approval required); proposal not executed until approved.",
        MUTATE_LEVEL,
        _TaskCreate,
        productivity_create_task,
        True,
    ),
    (
        "productivity.complete_task",
        "productivity",
        "Mark a task complete (approval required); handles recurrence.",
        MUTATE_LEVEL,
        _TaskComplete,
        productivity_complete_task,
        True,
    ),
    (
        "productivity.add_reminder",
        "productivity",
        "Add an in-app reminder (approval required); no external message.",
        MUTATE_LEVEL,
        _ReminderAdd,
        productivity_add_reminder,
        True,
    ),
    (
        "academics.list_courses",
        "academics",
        "List recorded courses.",
        Level.OBSERVE,
        _Base,
        academics_list_courses,
        False,
    ),
    (
        "academics.list_exams",
        "academics",
        "List upcoming exams.",
        Level.OBSERVE,
        _ExamWindow,
        academics_list_exams,
        False,
    ),
    (
        "academics.list_assignments",
        "academics",
        "List open assignments.",
        Level.OBSERVE,
        _Base,
        academics_list_assignments,
        False,
    ),
    (
        "academics.syllabus_completion",
        "academics",
        "Syllabus completion from recorded data; nothing invented.",
        Level.OBSERVE,
        _Base,
        academics_syllabus_completion,
        False,
    ),
    (
        "academics.weak_topics",
        "academics",
        "Identify weak topics from recorded confidence/reviews/sessions.",
        Level.OBSERVE,
        _Base,
        academics_weak_topics,
        False,
    ),
    (
        "academics.recommend_revision",
        "academics",
        "Recommend revision; suggestions not executed.",
        Level.OBSERVE,
        _Base,
        academics_recommend_revision,
        False,
    ),
    (
        "academics.generate_study_plan",
        "academics",
        "Generate a draft study plan for approval; no invented progress/results.",
        MUTATE_LEVEL,
        _StudyPlan,
        academics_generate_study_plan,
        True,
    ),
    (
        "academics.explain_topic",
        "academics",
        "Explain a difficult topic at a level; uses recorded context.",
        Level.OBSERVE,
        _Explain,
        academics_explain_topic,
        False,
    ),
    (
        "academics.exam_prep_report",
        "academics",
        "Generate exam preparation report from recorded data.",
        Level.PLAN,
        _ExamPrep,
        academics_exam_prep,
        False,
    ),
    (
        "skills.list",
        "skills",
        "List recorded skills + proficiency.",
        Level.OBSERVE,
        _Base,
        skills_list,
        False,
    ),
    (
        "skills.gap_analysis",
        "skills",
        "Identify skill gaps from recorded data.",
        Level.OBSERVE,
        _Base,
        skills_gaps,
        False,
    ),
    (
        "skills.recommend_next",
        "skills",
        "Recommend next learning steps.",
        Level.OBSERVE,
        _Base,
        skills_recommend_next,
        False,
    ),
    (
        "skills.generate_roadmap",
        "skills",
        "Generate a draft learning roadmap.",
        MUTATE_LEVEL,
        _Roadmap,
        skills_generate_roadmap,
        True,
    ),
    (
        "skills.practical_progress",
        "skills",
        "Track practical progress from recorded projects + assessments.",
        Level.OBSERVE,
        _Base,
        skills_practical_progress,
        False,
    ),
    (
        "career.analyze_resume",
        "career",
        "Analyze a recorded resume version; honest findings; nothing invented.",
        Level.PLAN,
        _ResumeAnalyze,
        career_analyze_resume,
        False,
    ),
    (
        "career.match_job",
        "career",
        "Match recorded skills/certifications against recorded job requirements.",
        Level.PLAN,
        _JobMatch,
        career_match_job,
        False,
    ),
    (
        "career.gap_analysis",
        "career",
        "Skill-gap analysis for a recorded job description.",
        Level.PLAN,
        _JobMatch,
        career_gap_analysis,
        False,
    ),
    (
        "career.prepare_interview",
        "career",
        "Interview preparation from recorded context.",
        Level.PLAN,
        _InterviewPrep,
        career_prepare_interview,
        False,
    ),
    (
        "career.application_tracking",
        "career",
        "Application tracking; no applications submitted; no messages sent.",
        Level.OBSERVE,
        _Base,
        career_application_tracking,
        False,
    ),
    (
        "career.progress",
        "career",
        "Career progress reporting from recorded data.",
        Level.OBSERVE,
        _Base,
        career_progress,
        False,
    ),
    (
        "projects.list",
        "projects",
        "List recorded projects.",
        Level.OBSERVE,
        _Base,
        projects_list,
        False,
    ),
    (
        "projects.overdue",
        "projects",
        "Overdue projects + milestones.",
        Level.OBSERVE,
        _Base,
        projects_overdue,
        False,
    ),
    (
        "health.summary",
        "health",
        "Fitness + wellness summary of recorded data; consent required; not medical advice; nothing invented.",  # noqa: E501
        Level.OBSERVE,
        _HealthSummary,
        health_summary_tool,
        False,
    ),
    (
        "health.consent_status",
        "health",
        "Check health consent status.",
        Level.OBSERVE,
        _Base,
        health_consent_status,
        False,
    ),
    (
        "relationships.upcoming",
        "relationships",
        "Upcoming relationship events + reminders; private; nothing sent.",
        Level.OBSERVE,
        _Base,
        relationships_upcoming,
        False,
    ),
    (
        "finance.monthly_summary",
        "finance",
        "Financial monthly summary from recorded manual records; no payments.",
        Level.OBSERVE,
        _Base,
        finance_monthly_summary,
        False,
    ),
    (
        "extracurricular.report",
        "extracurricular",
        "Extracurricular activity + achievement report.",
        Level.OBSERVE,
        _Base,
        extracurricular_report,
        False,
    ),
    (
        "goals.list",
        "goals",
        "List recorded goals + progress.",
        Level.OBSERVE,
        _Base,
        goals_list,
        False,
    ),
    (
        "goals.inconsistencies",
        "goals",
        "Identify inconsistencies in recorded goals.",
        Level.OBSERVE,
        _Base,
        goals_inconsistencies,
        False,
    ),
    (
        "goals.next_actions",
        "goals",
        "Realistic next actions; suggestions not executed.",
        Level.OBSERVE,
        _Base,
        goals_next_actions,
        False,
    ),
    (
        "knowledge.search",
        "knowledge",
        "Search recorded knowledge documents; content untrusted; never executed.",
        Level.OBSERVE,
        _KnowledgeSearch,
        knowledge_search_tool,
        False,
    ),
    (
        "digital_life.renewals",
        "digital_life",
        "Upcoming subscription renewals + domain expirations; no external writes.",
        Level.OBSERVE,
        _Base,
        digital_life_renewals,
        False,
    ),
    (
        "analytics.overview",
        "analytics",
        "Cross-module analytics overview from recorded data.",
        Level.OBSERVE,
        _Base,
        analytics_overview,
        False,
    ),
    (
        "life.prepare_week",
        "life",
        "Cross-domain weekly planning: academic + project + tasks + calendar availability + conflicts; proposals require approval.",  # noqa: E501
        Level.PLAN,
        _PrepareWeek,
        life_prepare_week,
        False,
    ),
]
