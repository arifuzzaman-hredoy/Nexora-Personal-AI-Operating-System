# mypy: ignore-errors
"""Skills & learning analytics + non-fabricating AI recommendations."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import CsrfProtected, CurrentUser, DbSession
from app.modules.life.base import audit_life
from app.modules.life.factory import serialize
from app.modules.life.models import (
    Certification,
    LearningGoal,
    LearningRoadmap,
    LearningSession,
    PracticalProject,
    Skill,
    SkillAssessment,
)

router = APIRouter(prefix="/skills", tags=["skills"])


@router.get("/overview")
async def overview(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    skills = list(
        (
            await db.scalars(
                select(Skill).where(Skill.user_id == user.id, Skill.status != "deleted")
            )
        ).all()
    )
    sessions = list(
        (await db.scalars(select(LearningSession).where(LearningSession.user_id == user.id))).all()
    )
    total_minutes = sum(session.duration_minutes or 0 for session in sessions)
    active_goals = list(
        (
            await db.scalars(
                select(LearningGoal).where(
                    LearningGoal.user_id == user.id, LearningGoal.status != "deleted"
                )
            )
        ).all()
    )
    expiring = list(
        (
            await db.scalars(
                select(Certification).where(
                    Certification.user_id == user.id,
                    Certification.expires_on.isnot(None),
                    Certification.expires_on <= date.today() + timedelta(days=60),
                )
            )
        ).all()
    )
    return {
        "skills_total": len(skills),
        "proficiency_avg": round(sum(s.proficiency for s in skills) / len(skills), 2)
        if skills
        else None,
        "learning_minutes_total": total_minutes,
        "sessions_total": len(sessions),
        "goals_open": sum(1 for goal in active_goals if goal.status != "done"),
        "certifications_expiring_60d": [serialize(row) for row in expiring],
    }


@router.get("/gaps")
async def identify_gaps(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    """Skill gaps = recorded proficiency shortfalls + unmet recorded goals.

    Nothing invents market requirements; job-requirement matching uses recorded
    job descriptions through ``/career``. Career opportunities are suggestions,
    not claims of eligibility.
    """
    skills = list(
        (
            await db.scalars(
                select(Skill).where(Skill.user_id == user.id, Skill.status != "deleted")
            )
        ).all()
    )
    gaps = []
    for skill in skills:
        proficiency = skill.proficiency or 0
        target = skill.target_proficiency or 0
        if target > proficiency:
            gaps.append(
                {
                    **serialize(skill),
                    "gap": target - proficiency,
                    "reason": "recorded proficiency below recorded target",
                    "suggested_next_steps": _next_steps(skill),
                }
            )
    gaps.sort(key=lambda item: item["gap"], reverse=True)
    return gaps


def _next_steps(skill: Skill) -> list[str]:
    proficiency = skill.proficiency or 0
    if proficiency <= 1:
        return [
            "Find an introductory resource on this skill",
            "Complete one small practical exercise",
            "Record a baseline self-assessment",
        ]
    if proficiency <= 3:
        return [
            "Complete one intermediate tutorial or course",
            "Build or extend a practical project",
            "Schedule a revision/assessment session",
        ]
    return [
        "Tackle a harder practical project",
        "Take an assessment or certification exam",
        "Teach or write up what you learned",
    ]


@router.get("/recommend-next")
async def recommend_next(
    db: DbSession, user: CurrentUser, limit: int = Query(10, ge=1, le=50)
) -> list[dict[str, Any]]:
    gaps = await identify_gaps(db, user)
    recommendations = [
        {
            "skill_id": item["id"],
            "skill": item["name"],
            "reason": item["reason"],
            "next_step": item["suggested_next_steps"][0]
            if item["suggested_next_steps"]
            else "Review progress",
            "all_suggestions": item["suggested_next_steps"],
            "requires_approval_to_add": True,
        }
        for item in gaps[:limit]
    ]
    return recommendations


@router.post("/roadmaps/generate", status_code=201)
async def generate_roadmap(
    payload: dict[str, Any], db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    """Generate a draft roadmap for a recorded (or newly named) skill.

    Milestones are proposed for approval; no progress is invented; nothing is
    auto-added to learning sessions or projects.
    """
    skill_id = payload.get("skill_id")
    skill_name = (payload.get("skill_name") or payload.get("name") or "").strip()
    skill: Skill | None = None
    if skill_id:
        import uuid as _uuid

        skill = await db.scalar(
            select(Skill).where(Skill.id == _uuid.UUID(str(skill_id)), Skill.user_id == user.id)
        )
    if skill is None and skill_name:
        skill = await db.scalar(
            select(Skill).where(Skill.user_id == user.id, Skill.name.ilike(skill_name))
        )
    if skill is None:
        raise ValueError("skill_id or skill_name for a recorded skill is required")

    horizon_weeks = int(payload.get("horizon_weeks", 12))
    horizon_weeks = max(1, min(horizon_weeks, 104))
    current = skill.proficiency or 0
    target = payload.get("target_proficiency", skill.target_proficiency or 5)
    start = date.today()
    total_ms = max(1, int(target) - current)
    per_milestone_weeks = max(1, horizon_weeks // (total_ms + 2))

    milestones = [
        {
            "week": per_milestone_weeks,
            "title": f"Complete introductory material for {skill.name}",
            "kind": "learning",
            "evidence": "resource completion recorded",
            "target_date": (start + timedelta(weeks=per_milestone_weeks)).isoformat(),
        }
    ]
    week = per_milestone_weeks
    step = 1
    while week < horizon_weeks and step <= total_ms:
        week += per_milestone_weeks
        milestones.append(
            {
                "week": week,
                "title": f"Raise recorded proficiency to {current + step}",
                "kind": "practice",
                "evidence": "practical project or assessment recorded",
                "target_date": (start + timedelta(weeks=min(week, horizon_weeks))).isoformat(),
            }
        )
        step += 1
    milestones.append(
        {
            "week": horizon_weeks,
            "title": "Final practical project + self-assessment",
            "kind": "project",
            "evidence": "practical project recorded + skill assessment",
            "target_date": (start + timedelta(weeks=horizon_weeks)).isoformat(),
        }
    )

    roadmap = LearningRoadmap(
        user_id=user.id,
        skill_id=skill.id,
        title=payload.get("title") or f"{skill.name} roadmap",
        milestones=milestones,
        start_date=start,
        target_date=start + timedelta(weeks=horizon_weeks),
        progress=0,
        generated_by="ai",
        status="draft",
    )
    db.add(roadmap)
    await db.flush()
    await audit_life(db, user.id, "skills.roadmap.generated", "learning_roadmap", str(roadmap.id))
    await db.commit()
    return serialize(roadmap)


@router.get("/practical-progress")
async def practical_progress(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    projects = list(
        (
            await db.scalars(
                select(PracticalProject).where(
                    PracticalProject.user_id == user.id, PracticalProject.status != "deleted"
                )
            )
        ).all()
    )
    completed = sum(
        1 for project in projects if project.status in {"done", "completed"} or project.completed_on
    )
    hours = sum(float(project.hours_spent or 0) for project in projects)
    assessments = list(
        (await db.scalars(select(SkillAssessment).where(SkillAssessment.user_id == user.id))).all()
    )
    return {
        "practical_projects_total": len(projects),
        "practical_projects_completed": completed,
        "hours_spent": hours,
        "assessments_recorded": len(assessments),
        "note": "Only recorded progress is reported.",
    }
