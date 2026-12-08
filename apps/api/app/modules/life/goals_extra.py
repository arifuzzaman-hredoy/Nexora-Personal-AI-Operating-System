# mypy: ignore-errors
"""Goals & future planning: inconsistency detection + realistic next actions."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CsrfProtected, CurrentUser, DbSession
from app.core.errors import NotFound
from app.modules.life.base import audit_life
from app.modules.life.factory import serialize
from app.modules.life.models import Goal, GoalDependency, GoalMilestone, GoalReview, Task

router = APIRouter(prefix="/goals", tags=["goals"])


async def _owned(db: DbSession, user_id: uuid.UUID, goal_id: uuid.UUID) -> Goal:
    goal = await db.scalar(select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id))
    if goal is None:
        raise NotFound("goal not found")
    return goal


@router.get("/inconsistencies")
async def identify_inconsistencies(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    """Surface contradictions + unrealistic plans in recorded goals.

    Findings are evidence-based suggestions only; nothing is auto-corrected.
    """
    goals = list(
        (
            await db.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status != "deleted"))
        ).all()
    )
    milestones = list(
        (
            await db.scalars(
                select(GoalMilestone).where(
                    GoalMilestone.user_id == user.id, GoalMilestone.status != "deleted"
                )
            )
        ).all()
    )
    dependencies = list(
        (await db.scalars(select(GoalDependency).where(GoalDependency.user_id == user.id))).all()
    )
    tasks = list(  # noqa: F841
        (
            await db.scalars(select(Task).where(Task.user_id == user.id, Task.status != "deleted"))
        ).all()
    )

    findings: list[dict[str, Any]] = []
    today = date.today()
    by_id = {goal.id: goal for goal in goals}

    for goal in goals:
        if (
            goal.target_date
            and goal.target_date < today
            and (goal.progress or 0) < 100
            and goal.status != "done"
        ):
            findings.append(
                {
                    "goal_id": str(goal.id),
                    "kind": "overdue_goal",
                    "title": goal.title,
                    "message": "Goal target date has passed without recorded completion.",
                    "suggested_action": "Review scope; reschedule with a realistic new target or reduce scope.",  # noqa: E501
                }
            )
        if goal.status == "done" and (goal.progress or 0) < 100:
            findings.append(
                {
                    "goal_id": str(goal.id),
                    "kind": "status_progress_mismatch",
                    "title": goal.title,
                    "message": "Goal marked done but recorded progress < 100.",
                    "suggested_action": "Set progress to 100 or reopen the goal.",
                }
            )
        if (goal.progress or 0) >= 100 and goal.status != "done":
            findings.append(
                {
                    "goal_id": str(goal.id),
                    "kind": "status_progress_mismatch",
                    "title": goal.title,
                    "message": "Goal progress is 100 but status is not done.",
                    "suggested_action": "Mark the goal done or adjust progress.",
                }
            )
        # Target date earlier than recorded milestone dates?
        goal_milestones = [m for m in milestones if m.goal_id == goal.id]
        if goal.target_date:
            late = [
                m for m in goal_milestones if m.target_date and m.target_date > goal.target_date
            ]
            if late:
                findings.append(
                    {
                        "goal_id": str(goal.id),
                        "kind": "milestone_after_goal",
                        "title": goal.title,
                        "message": f"{len(late)} milestone(s) target dates fall after the goal target date.",  # noqa: E501
                        "suggested_action": "Adjust milestone dates or extend the goal target date.",  # noqa: E501
                    }
                )
        if not goal_milestones and goal.goal_type in {"long_term", "life", "strategic"}:
            findings.append(
                {
                    "goal_id": str(goal.id),
                    "kind": "no_milestones",
                    "title": goal.title,
                    "message": "Long-term goal has no recorded milestones.",
                    "suggested_action": "Break the goal into dated milestones.",
                }
            )

    # Dependency cycles + missing dependencies + ordering conflicts.
    graph: dict[uuid.UUID, list[uuid.UUID]] = {}
    for dep in dependencies:
        graph.setdefault(dep.goal_id, []).append(dep.depends_on_goal_id)
        if dep.depends_on_goal_id not in by_id:
            findings.append(
                {
                    "goal_id": str(dep.goal_id),
                    "kind": "missing_dependency",
                    "message": "Dependency references a goal that no longer exists.",
                    "suggested_action": "Remove or repoint the dependency.",
                }
            )
    visiting: set[uuid.UUID] = set()
    done: set[uuid.UUID] = set()

    def _cycle(node: uuid.UUID, path: list[uuid.UUID]) -> None:
        if node in done:
            return
        if node in visiting:
            findings.append(
                {
                    "goal_id": str(node),
                    "kind": "dependency_cycle",
                    "message": "Goal dependency cycle detected.",
                    "suggested_action": "Remove one dependency edge to break the cycle.",
                }
            )
            return
        visiting.add(node)
        for nxt in graph.get(node, []):
            _cycle(nxt, path + [node])  # noqa: RUF005
        visiting.discard(node)
        done.add(node)

    for goal in goals:
        _cycle(goal.id, [])

    # Duplicate titles with conflicting target dates.
    seen: dict[str, Goal] = {}
    for goal in goals:
        key = (goal.title or "").strip().lower()
        if not key:
            continue
        if key in seen and seen[key].target_date != goal.target_date:
            findings.append(
                {
                    "goal_id": str(goal.id),
                    "kind": "conflicting_duplicate",
                    "title": goal.title,
                    "message": "Two goals share a title but have different target dates.",
                    "suggested_action": "Merge or disambiguate the goals.",
                }
            )
        else:
            seen[key] = goal

    return findings


@router.get("/next-actions")
async def realistic_next_actions(
    db: DbSession, user: CurrentUser, limit: int = 10
) -> list[dict[str, Any]]:
    """Suggest concrete next actions based on recorded gaps; never executes."""
    goals = list(
        (
            await db.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status != "deleted"))
        ).all()
    )
    milestones = list(
        (
            await db.scalars(
                select(GoalMilestone).where(
                    GoalMilestone.user_id == user.id, GoalMilestone.status != "deleted"
                )
            )
        ).all()
    )
    inconsistencies = await identify_inconsistencies(db, user)
    actions: list[dict[str, Any]] = []

    open_goals = [goal for goal in goals if goal.status != "done" and (goal.progress or 0) < 100]
    open_goals.sort(key=lambda goal: (goal.target_date or date.max, -(goal.progress or 0)))
    for goal in open_goals:
        goal_milestones = sorted(
            [m for m in milestones if m.goal_id == goal.id and not m.completed_at],
            key=lambda m: m.target_date or date.max,
        )
        if goal_milestones:
            nxt = goal_milestones[0]
            action = f"Work on milestone: {nxt.title}"
            kind = "milestone"
        elif (goal.progress or 0) == 0:
            action = "Define 2-3 concrete milestones for this goal"
            kind = "planning"
        else:
            action = "Review progress and record the next concrete step"
            kind = "review"
        actions.append(
            {
                "goal_id": str(goal.id),
                "goal": goal.title,
                "next_action": action,
                "kind": kind,
                "due": (
                    goal_milestones[0].target_date.isoformat()
                    if goal_milestones and goal_milestones[0].target_date
                    else (goal.target_date.isoformat() if goal.target_date else None)
                ),
                "reason": "recorded goal in progress; next recorded milestone"
                if goal_milestones
                else "no recorded incomplete milestones",
                "requires_approval_to_execute": True,
            }
        )
    for finding in inconsistencies:
        if finding["kind"] in {
            "overdue_goal",
            "dependency_cycle",
            "milestone_after_goal",
            "no_milestones",
        }:
            actions.insert(
                0,
                {
                    "goal_id": finding.get("goal_id"),
                    "goal": finding.get("title", ""),
                    "next_action": finding["suggested_action"],
                    "kind": "inconsistency",
                    "reason": finding["message"],
                    "requires_approval_to_execute": True,
                },
            )
    return actions[: max(1, min(limit, 50))]


@router.post("/reviews", status_code=201)
async def create_review(
    payload: dict[str, Any], db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    goal_id = payload.get("goal_id")
    if not goal_id:
        raise ValueError("goal_id is required")
    goal = await _owned(db, user.id, uuid.UUID(str(goal_id)))
    review = GoalReview(
        user_id=user.id,
        goal_id=goal.id,
        review_date=date.today(),
        progress=int(payload.get("progress", goal.progress or 0)),
        notes=payload.get("notes", ""),
        adjustments=payload.get("adjustments", ""),
        next_actions=payload.get("next_actions", []),
    )
    if payload.get("progress") is not None:
        goal.progress = int(payload["progress"])
    db.add(review)
    await db.flush()
    await audit_life(db, user.id, "goals.review.created", "goal_review", str(review.id))
    await db.commit()
    return serialize(review)


@router.post("/strategic-plans/generate", status_code=201)
async def generate_strategic_plan(
    payload: dict[str, Any], db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    """Draft a strategic plan from recorded goals; nothing is executed."""
    horizon = payload.get("horizon", "yearly")
    goals = list(
        (
            await db.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status != "deleted"))
        ).all()
    )
    inconsistencies = await identify_inconsistencies(db, user)
    content = {
        "objectives": [
            {
                "title": goal.title,
                "progress": goal.progress or 0,
                "target_date": goal.target_date.isoformat() if goal.target_date else None,
            }
            for goal in goals
            if goal.status != "done"
        ][:20],
        "inconsistencies": inconsistencies[:20],
        "realistic_next_actions": (await realistic_next_actions(db, user, limit=10)),
        "note": "Draft for review; no actions are executed; no progress is invented.",
    }
    from app.modules.life.models import StrategicPlan

    plan = StrategicPlan(
        user_id=user.id,
        title=payload.get("title") or f"Strategic plan ({horizon})",
        horizon=horizon,
        content=content,
        start_date=date.today(),
        end_date=date.today() + timedelta(days=365 if horizon == "yearly" else 90),
        generated_by="ai",
        status="draft",
    )
    db.add(plan)
    await db.flush()
    await audit_life(db, user.id, "goals.strategic_plan.generated", "strategic_plan", str(plan.id))
    await db.commit()
    return serialize(plan)
