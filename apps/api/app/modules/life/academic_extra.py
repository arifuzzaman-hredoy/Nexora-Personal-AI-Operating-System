# mypy: ignore-errors
"""Academic analytics + AI-assisted (non-fabricating) study planning.

AI generation capabilities produce *drafts for approval*; nothing invents
academic results, syllabus progress, exam scores, or claimed completion.
Explanations of difficult topics are routed through the Master Orchestrator
(tool ``academics.explain_topic``); this module keeps deterministic, evidence
based reports on top of recorded data only.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import CsrfProtected, CurrentUser, DbSession
from app.core.errors import Conflict, NotFound
from app.db.base import utcnow
from app.modules.life.base import audit_life
from app.modules.life.factory import serialize
from app.modules.life.models import (
    Assignment,
    Chapter,
    ClassSchedule,
    Exam,
    Result,
    StudyPlan,
    StudySession,
    Subject,
    Syllabus,
    Task,
    Topic,
)

router = APIRouter(prefix="/academics", tags=["academics"])


# ---------------------------------------------------------------------------
# Syllabus completion + weak topic identification (recorded data only)
# ---------------------------------------------------------------------------


@router.get("/syllabus-completion")
async def syllabus_completion(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    chapters = list(
        (
            await db.scalars(
                select(Chapter).where(Chapter.user_id == user.id, Chapter.status != "deleted")
            )
        ).all()
    )
    topics = list(
        (
            await db.scalars(
                select(Topic).where(Topic.user_id == user.id, Topic.status != "deleted")
            )
        ).all()
    )
    by_chapter: dict[str, list[Topic]] = {}
    for topic in topics:
        key = str(topic.chapter_id) if topic.chapter_id else "unassigned"
        by_chapter.setdefault(key, []).append(topic)

    chapter_rows = []
    total_topics = len(topics)
    completed_topics = 0
    for chapter in chapters:
        chapter_topics = by_chapter.get(str(chapter.id), [])
        done = sum(
            1 for topic in chapter_topics if (topic.status == "done") or topic.confidence >= 4
        )
        completed_topics += done
        count = len(chapter_topics)
        progress = round(100 * done / count) if count else (chapter.progress or 0)
        chapter_rows.append(
            {
                "chapter_id": str(chapter.id),
                "title": chapter.title,
                "topics_total": count,
                "topics_completed": done,
                "progress": progress,
            }
        )
    chapters_done = sum(1 for row in chapter_rows if row["progress"] >= 100)
    return {
        "chapters_total": len(chapters),
        "chapters_completed": chapters_done,
        "topics_total": total_topics,
        "topics_completed": completed_topics,
        "overall_progress": round(100 * completed_topics / total_topics) if total_topics else None,
        "chapters": chapter_rows,
        "calculation_definitions": {
            "topic_completed": "topic.status == 'done' or topic.confidence >= 4",
            "chapter_progress": "topics_completed / topics_total * 100; chapter.progress if no topics",  # noqa: E501
            "overall_progress": "topics_completed / topics_total * 100 across all recorded topics",
        },
        "note": "Only recorded progress is reported; no completion is invented.",
    }


@router.get("/weak-topics")
async def weak_topics(
    db: DbSession, user: CurrentUser, limit: int = Query(20, ge=1, le=100)
) -> list[dict[str, Any]]:
    topics = list(
        (
            await db.scalars(
                select(Topic).where(Topic.user_id == user.id, Topic.status != "deleted")
            )
        ).all()
    )
    sessions = list(
        (await db.scalars(select(StudySession).where(StudySession.user_id == user.id))).all()
    )
    session_counts: dict[str, int] = {}
    for session in sessions:
        if session.topic_id:
            session_counts[str(session.topic_id)] = session_counts.get(str(session.topic_id), 0) + 1
    now = utcnow()
    scored = []
    for topic in topics:
        reasons = []
        if topic.confidence <= 2:
            reasons.append("low recorded confidence")
        if topic.difficulty == "hard":
            reasons.append("marked hard")
        if topic.last_reviewed_at is None:
            reasons.append("never reviewed")
        elif (
            now - topic.last_reviewed_at.replace(tzinfo=now.tzinfo)
            if topic.last_reviewed_at.tzinfo is None
            else now - topic.last_reviewed_at
        ).days >= 14:
            reasons.append("not reviewed in 14+ days")
        if session_counts.get(str(topic.id), 0) == 0:
            reasons.append("no study sessions recorded")
        if not reasons:
            continue
        scored.append(
            {
                **serialize(topic),
                "reasons": reasons,
                "weakness_score": (5 - min(5, topic.confidence)) + len(reasons),
            }
        )
    scored.sort(key=lambda item: item["weakness_score"], reverse=True)
    return scored[:limit]


@router.get("/recommend-revision")
async def recommend_revision(
    db: DbSession, user: CurrentUser, limit: int = Query(10, ge=1, le=50)
) -> list[dict[str, Any]]:
    """Suggest which recorded topics to revise; suggestions are not executed."""
    weak = await weak_topics(db, user, limit=limit)
    recommendations = []
    for item in weak:
        recommendations.append(
            {
                "topic_id": item["id"],
                "title": item["title"],
                "reasons": item["reasons"],
                "suggested_action": {
                    "type": "schedule_revision",
                    "duration_minutes": 30 if item.get("difficulty") != "hard" else 45,
                    "requires_approval": True,
                    "note": "Create a revision session only if the user approves.",
                },
            }
        )
    return recommendations


@router.post("/study-plans/generate", status_code=201)
async def generate_study_plan(
    payload: dict[str, Any], db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    """Generate a *draft* study plan from recorded deadlines + weak topics.

    Requires user approval to apply; never invents progress or results. The
    draft is saved with ``generated_by='ai'`` + ``approved=false`` and status
    ``draft``; nothing is added to productivity without explicit approval.
    """
    days = int(payload.get("days", 7))
    days = max(1, min(days, 60))
    hours_per_day = float(payload.get("hours_per_day", 2))
    hours_per_day = max(0.5, min(hours_per_day, 12))
    start = date.today()
    end = start + timedelta(days=days)

    weak = await weak_topics(db, user, limit=30)
    now = utcnow()
    exams = list(
        (
            await db.scalars(
                select(Exam).where(
                    Exam.user_id == user.id,
                    Exam.status != "deleted",
                    Exam.exam_date >= now,
                )
            )
        ).all()
    )
    # filter exams within horizon in python for clarity
    exams = [exam for exam in exams if now <= exam.exam_date <= now + timedelta(days=days)]
    assignments = list(
        (
            await db.scalars(
                select(Assignment).where(
                    Assignment.user_id == user.id,
                    Assignment.status != "deleted",
                    Assignment.deadline.isnot(None),
                )
            )
        ).all()
    )
    assignments = [
        a
        for a in assignments
        if a.deadline
        and now <= a.deadline <= now + timedelta(days=days)
        and a.status not in {"done", "completed", "submitted"}
    ]

    slots_per_day = max(1, int(hours_per_day * 2))  # 30-minute blocks
    schedule: list[dict[str, Any]] = []
    day = start
    weak_cycle = weak or []
    idx = 0
    while day < end:
        blocks = slots_per_day
        # Reserve one block on exam/assignment days for review of that subject.
        exam_titles = [exam.title for exam in exams if exam.exam_date.date() == day]
        assignment_titles = [
            a.title for a in assignments if a.deadline and a.deadline.date() == day
        ]
        if exam_titles or assignment_titles:
            title = (exam_titles + assignment_titles)[0]
            schedule.append(
                {
                    "day": day.isoformat(),
                    "duration_minutes": 30,
                    "focus": f"Review for: {title}",
                    "kind": "exam_prep" if exam_titles else "assignment",
                    "source": "recorded deadline",
                }
            )
            blocks -= 1
        for _ in range(max(0, blocks)):
            if weak_cycle:
                topic = weak_cycle[idx % len(weak_cycle)]
                focus = topic["title"]
                kind = "weak_topic_revision"
                source = "recorded weak topic"
                idx += 1
            else:
                focus = "Review recorded syllabus material"
                kind = "review"
                source = "recorded syllabus"
            schedule.append(
                {
                    "day": day.isoformat(),
                    "duration_minutes": 30,
                    "focus": focus,
                    "kind": kind,
                    "source": source,
                }
            )
        day = day + timedelta(days=1)

    upcoming_exams = [
        {"title": exam.title, "date": exam.exam_date.isoformat(), "syllabus": exam.syllabus or ""}
        for exam in exams
    ]
    upcoming_assignments = [
        {"title": a.title, "deadline": a.deadline.isoformat() if a.deadline else None}
        for a in assignments
    ]

    plan = StudyPlan(
        user_id=user.id,
        title=payload.get("title") or f"Study plan {start.isoformat()} → {end.isoformat()}",
        start_date=start,
        end_date=end,
        goals=payload.get("goals") or [],
        content={
            "schedule": schedule,
            "hours_per_day": hours_per_day,
            "weak_topics_considered": [item["title"] for item in weak[:10]],
            "upcoming_exams": upcoming_exams,
            "upcoming_assignments": upcoming_assignments,
            "note": "Draft for approval; adds nothing to productivity until approved. No results or progress invented.",  # noqa: E501
        },
        generated_by="ai",
        approved=False,
        status="draft",
    )
    db.add(plan)
    await db.flush()
    await audit_life(db, user.id, "academics.study_plan.generated", "study_plan", str(plan.id))
    await db.commit()
    return serialize(plan)


@router.post("/study-plans/{plan_id}/apply")
async def apply_study_plan(
    plan_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    """Owner approval: turn a draft plan into real productivity tasks.

    One task is created per scheduled 30-minute block, tagged with the plan id.
    Applying is idempotent: a second call never duplicates tasks. Nothing is
    marked complete and no study progress is invented.
    """
    plan = await db.get(StudyPlan, plan_id)
    if plan is None or plan.user_id != user.id or plan.status == "deleted":
        raise NotFound("Study plan not found")

    applied = int((plan.meta or {}).get("applied_task_count", 0))
    if applied:
        return {
            **serialize(plan),
            "tasks_created": 0,
            "already_applied": True,
            "message": "This plan was already applied; no duplicate tasks were created.",
        }

    content = plan.content if isinstance(plan.content, dict) else {}
    schedule = content.get("schedule") or []
    if not isinstance(schedule, list) or not schedule:
        raise Conflict(
            "Study plan has no schedule blocks to apply", code="EMPTY_STUDY_PLAN"
        )

    blocks = [block for block in schedule if isinstance(block, dict) and block.get("day")]
    if not blocks:
        raise Conflict(
            "Study plan has no dated schedule blocks to apply", code="EMPTY_STUDY_PLAN"
        )
    if len(blocks) > 500:
        raise Conflict(
            "Study plan is too large to apply at once (limit 500 blocks)",
            code="STUDY_PLAN_TOO_LARGE",
        )

    created = 0
    for block in blocks:
        try:
            day = date.fromisoformat(str(block["day"]))
        except ValueError:
            continue
        focus = str(block.get("focus") or "Study block")[:500]
        duration = int(block.get("duration_minutes") or 30)
        db.add(
            Task(
                user_id=user.id,
                title=f"{focus} ({duration} min)",
                description=(
                    f"From study plan '{plan.title}'. Kind: {block.get('kind', 'review')}. "
                    f"Source: {block.get('source', 'plan')}."
                ),
                priority="medium",
                deadline=datetime.combine(day, time(20, 0), tzinfo=UTC),
                estimated_minutes=max(5, min(duration, 240)),
                tags=["study-plan", str(plan.id)],
                source="study_plan",
                meta={"study_plan_id": str(plan.id), "kind": block.get("kind", "review")},
            )
        )
        created += 1

    if created == 0:
        raise Conflict("No valid dated blocks found in this plan", code="EMPTY_STUDY_PLAN")

    plan.approved = True
    plan.status = "active"
    plan.meta = {**(plan.meta or {}), "applied_task_count": created}
    await audit_life(
        db,
        user.id,
        "academics.study_plan.applied",
        "study_plan",
        str(plan.id),
        meta={"tasks_created": created},
        level=1,
    )
    await db.commit()
    return {**serialize(plan), "tasks_created": created, "already_applied": False}


class ExamPrepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extra_notes: str = Field("", max_length=4000)


@router.post("/exams/{exam_id}/prep-report")
async def exam_prep_report(
    exam_id: uuid.UUID,
    payload: ExamPrepRequest,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    exam = await db.scalar(select(Exam).where(Exam.id == exam_id, Exam.user_id == user.id))
    if exam is None:
        raise NotFound("exam not found")
    # Recorded subject + chapter + topic + past result context only.
    subject = None
    if exam.subject_id:
        subject = await db.scalar(select(Subject).where(Subject.id == exam.subject_id))
    chapters: list[Chapter] = []
    topics: list[Topic] = []
    if subject is not None:
        chapters = list(
            (
                await db.scalars(
                    select(Chapter).where(
                        Chapter.subject_id == subject.id, Chapter.user_id == user.id
                    )
                )
            ).all()
        )
        if chapters:
            topics = list(
                (
                    await db.scalars(
                        select(Topic).where(
                            Topic.chapter_id.in_([c.id for c in chapters]), Topic.user_id == user.id
                        )
                    )
                ).all()
            )
    past_results = list(
        (
            await db.scalars(
                select(Result).where(
                    Result.user_id == user.id, Result.subject_id == exam.subject_id
                )
            )
        ).all()
    )
    recorded_syllabus = exam.syllabus or ""
    syllabus_row = None
    if exam.course_id:
        syllabus_row = await db.scalar(
            select(Syllabus)
            .where(Syllabus.course_id == exam.course_id, Syllabus.user_id == user.id)
            .limit(1)
        )
    weak = [topic.title for topic in topics if topic.confidence <= 2 or topic.difficulty == "hard"]
    incomplete = [
        topic.title for topic in topics if not (topic.status == "done" or topic.confidence >= 4)
    ]
    days_left = (exam.exam_date - utcnow()).days
    report = {
        "exam": serialize(exam),
        "subject": serialize(subject) if subject else None,
        "days_until_exam": days_left if days_left >= 0 else 0,
        "exam_already_passed": exam.exam_date < utcnow(),
        "recorded_syllabus": recorded_syllabus or (syllabus_row.content if syllabus_row else ""),
        "chapters": [{"title": c.title, "progress": c.progress} for c in chapters],
        "topics_total": len(topics),
        "weak_topics_recorded": weak,
        "incomplete_topics_recorded": incomplete,
        "past_results_recorded": [
            {
                "title": r.title,
                "score": float(r.score),
                "max_score": float(r.max_score),
                "grade": r.grade,
            }
            for r in past_results
        ],
        "suggested_focus": weak or incomplete or ["Review recorded syllabus material"],
        "suggested_daily_minutes": 30 if days_left <= 3 else 45,
        "extra_notes": payload.extra_notes,
        "note": "Report uses recorded data only; no scores, results, or readiness are invented.",
    }
    return report


@router.get("/class-schedule")
async def class_schedule(
    db: DbSession, user: CurrentUser, day_of_week: int | None = Query(None, ge=0, le=6)
) -> list[dict[str, Any]]:
    stmt = select(ClassSchedule).where(
        ClassSchedule.user_id == user.id, ClassSchedule.status != "deleted"
    )
    if day_of_week is not None:
        stmt = stmt.where(ClassSchedule.day_of_week == day_of_week)
    stmt = stmt.order_by(ClassSchedule.day_of_week, ClassSchedule.start_time)
    rows = list((await db.scalars(stmt)).all())
    return [serialize(row) for row in rows]


@router.get("/schedule-conflicts")
async def schedule_conflicts(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.scalars(
                select(ClassSchedule).where(
                    ClassSchedule.user_id == user.id, ClassSchedule.status != "deleted"
                )
            )
        ).all()
    )
    conflicts = []
    by_day: dict[int, list[ClassSchedule]] = {}
    for row in rows:
        by_day.setdefault(row.day_of_week, []).append(row)
    for day, entries in by_day.items():
        entries.sort(key=lambda e: e.start_time)
        for first, second in zip(entries, entries[1:]):  # noqa: B905,RUF007
            if first.end_time > second.start_time:
                conflicts.append(
                    {
                        "day_of_week": day,
                        "a": {
                            "id": str(first.id),
                            "title": first.title,
                            "start": first.start_time.isoformat(),
                            "end": first.end_time.isoformat(),
                        },
                        "b": {
                            "id": str(second.id),
                            "title": second.title,
                            "start": second.start_time.isoformat(),
                            "end": second.end_time.isoformat(),
                        },
                    }
                )
    return conflicts
