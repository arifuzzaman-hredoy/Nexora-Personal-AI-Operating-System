# mypy: ignore-errors
"""Productivity reports, subtasks, completion, recurrence, reminders, habits."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import CsrfProtected, CurrentUser, DbSession
from app.core.errors import NotFound, ValidationFailed
from app.db.base import utcnow
from app.modules.life.base import audit_life
from app.modules.life.factory import serialize
from app.modules.life.models import Habit, HabitLog, Reminder, Task, TaskDependency

router = APIRouter(prefix="/productivity", tags=["productivity"])

DONE = "done"
COMPLETED_STATES = {"done", "completed", "cancelled", "canceled"}


def _start_of_day(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=utcnow().tzinfo)


def _advance_recurrence(moment: datetime, recurrence: str) -> datetime:
    if recurrence == "daily":
        return moment + timedelta(days=1)
    if recurrence == "weekly":
        return moment + timedelta(weeks=1)
    if recurrence == "monthly":
        month = moment.month + 1
        year = moment.year
        if month > 12:
            month = 1
            year += 1
        day = min(moment.day, 28)
        return moment.replace(year=year, month=month, day=day)
    return moment


# ---------------------------------------------------------------------------
# Dashboards
# ---------------------------------------------------------------------------


@router.get("/today")
async def today(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    day = date.today()
    start = _start_of_day(day)
    end = start + timedelta(days=1)
    rows = list(
        (
            await db.scalars(select(Task).where(Task.user_id == user.id, Task.status != "deleted"))
        ).all()
    )
    todays = [
        serialize(task)
        for task in rows
        if task.status not in COMPLETED_STATES
        and task.deadline is not None
        and start <= task.deadline < end
    ]
    no_deadline_today = [
        serialize(task)
        for task in rows
        if task.status not in COMPLETED_STATES
        and task.deadline is None
        and task.start_at is not None
        and start <= task.start_at < end
    ]
    completed_today = [
        serialize(task)
        for task in rows
        if task.status in COMPLETED_STATES
        and task.completed_at is not None
        and start <= task.completed_at < end
    ]
    plans = list(
        (
            await db.scalars(
                select(Reminder).where(
                    Reminder.user_id == user.id,
                    Reminder.remind_at >= start,
                    Reminder.remind_at < end,
                    Reminder.status != "deleted",
                )
            )
        ).all()
    )
    reminders_today = [serialize(row) for row in plans]
    return {
        "date": day.isoformat(),
        "due_today": todays,
        "scheduled_today": no_deadline_today,
        "completed_today": completed_today,
        "reminders_today": reminders_today,
        "open_total": sum(1 for task in rows if task.status not in COMPLETED_STATES | {"deleted"}),
    }


@router.get("/upcoming")
async def upcoming(
    db: DbSession, user: CurrentUser, days: int = Query(7, ge=1, le=90)
) -> list[dict[str, Any]]:
    now = utcnow()
    until = now + timedelta(days=days)
    rows = list(
        (
            await db.scalars(
                select(Task)
                .where(
                    Task.user_id == user.id,
                    Task.status != "deleted",
                    Task.deadline.isnot(None),
                    Task.deadline >= now,
                    Task.deadline <= until,
                )
                .order_by(Task.deadline.asc())
            )
        ).all()
    )
    open_rows = [row for row in rows if row.status not in COMPLETED_STATES]
    return [serialize(row) for row in open_rows]


@router.get("/overdue")
async def overdue(db: DbSession, user: CurrentUser) -> list[dict[str, Any]]:
    now = utcnow()
    rows = list(
        (
            await db.scalars(
                select(Task)
                .where(
                    Task.user_id == user.id,
                    Task.status != "deleted",
                    Task.deadline.isnot(None),
                    Task.deadline < now,
                )
                .order_by(Task.deadline.asc())
            )
        ).all()
    )
    return [serialize(row) for row in rows if row.status not in COMPLETED_STATES]


@router.get("/reports/weekly")
async def weekly_report(
    db: DbSession, user: CurrentUser, week_start: date | None = Query(None)
) -> dict[str, Any]:
    if week_start is None:
        today = date.today()
        week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=7)
    start_dt = _start_of_day(week_start)
    end_dt = _start_of_day(week_end)

    created = list(
        (
            await db.scalars(
                select(Task).where(
                    Task.user_id == user.id,
                    Task.created_at >= start_dt,
                    Task.created_at < end_dt,
                )
            )
        ).all()
    )
    completed = list(
        (
            await db.scalars(
                select(Task).where(
                    Task.user_id == user.id,
                    Task.status == DONE,
                    Task.completed_at.isnot(None),
                    Task.completed_at >= start_dt,
                    Task.completed_at < end_dt,
                )
            )
        ).all()
    )
    due_in_week = list(
        (
            await db.scalars(
                select(Task).where(
                    Task.user_id == user.id,
                    Task.status != "deleted",
                    Task.deadline.isnot(None),
                    Task.deadline >= start_dt,
                    Task.deadline < end_dt,
                )
            )
        ).all()
    )
    habit_logs = list(
        (
            await db.scalars(
                select(HabitLog).where(
                    HabitLog.user_id == user.id,
                    HabitLog.log_date >= week_start,
                    HabitLog.log_date < week_end,
                )
            )
        ).all()
    )
    habit_completed = sum(1 for row in habit_logs if row.completed)

    tasks_created = len(created)
    tasks_completed = len(completed)
    tasks_due = len(due_in_week)
    tasks_due_completed = sum(1 for task in due_in_week if task.status in COMPLETED_STATES)
    overdue_now = list(
        (
            await db.scalars(
                select(Task).where(
                    Task.user_id == user.id,
                    Task.status != "deleted",
                    Task.deadline.isnot(None),
                    Task.deadline < utcnow(),
                )
            )
        ).all()
    )
    overdue_open = [task for task in overdue_now if task.status not in COMPLETED_STATES]
    estimated = sum(task.estimated_minutes or 0 for task in completed)
    actual = sum(task.actual_minutes or 0 for task in completed)

    return {
        "week_start": week_start.isoformat(),
        "week_end": (week_end - timedelta(days=1)).isoformat(),
        "calculation_definitions": {
            "tasks_created": "tasks created in week",
            "tasks_completed": "tasks with completed_at in week and status=done",
            "tasks_due": "tasks with deadline in week",
            "tasks_due_completed": "tasks due in week that are in a completed state",
            "completion_rate_due": "tasks_due_completed / tasks_due when tasks_due > 0",
            "completion_rate_created": "tasks_completed / tasks_created when tasks_created > 0",
            "habit_completions": "habit_logs marked completed in week",
            "overdue_open": "open tasks with deadline before now",
            "estimated_minutes_completed": "sum estimated_minutes of tasks completed in week",
            "actual_minutes_completed": "sum actual_minutes of tasks completed in week",
        },
        "tasks_created": tasks_created,
        "tasks_completed": tasks_completed,
        "tasks_due": tasks_due,
        "tasks_due_completed": tasks_due_completed,
        "completion_rate_due": round(tasks_due_completed / tasks_due, 3) if tasks_due else None,
        "completion_rate_created": round(tasks_completed / tasks_created, 3)
        if tasks_created
        else None,
        "habit_completions": habit_completed,
        "habit_log_entries": len(habit_logs),
        "overdue_open": len(overdue_open),
        "estimated_minutes_completed": estimated,
        "actual_minutes_completed": actual,
    }


@router.get("/stats")
async def completion_stats(
    db: DbSession, user: CurrentUser, days: int = Query(30, ge=1, le=365)
) -> dict[str, Any]:
    since = utcnow() - timedelta(days=days)
    all_open = list(
        (
            await db.scalars(select(Task).where(Task.user_id == user.id, Task.status != "deleted"))
        ).all()
    )
    completed_in_period = list(
        (
            await db.scalars(
                select(Task).where(
                    Task.user_id == user.id,
                    Task.status == DONE,
                    Task.completed_at.isnot(None),
                    Task.completed_at >= since,
                )
            )
        ).all()
    )
    open_tasks = [task for task in all_open if task.status not in COMPLETED_STATES]
    by_priority: dict[str, int] = {}
    for task in open_tasks:
        by_priority[task.priority or "medium"] = by_priority.get(task.priority or "medium", 0) + 1
    by_status: dict[str, int] = {}
    for task in all_open:
        by_status[task.status] = by_status.get(task.status, 0) + 1
    total_progress = sum(min(100, max(0, task.progress or 0)) for task in open_tasks)
    return {
        "period_days": days,
        "open": len(open_tasks),
        "completed_in_period": len(completed_in_period),
        "by_priority_open": by_priority,
        "by_status": by_status,
        "avg_progress_open": round(total_progress / len(open_tasks), 1) if open_tasks else None,
        "subtasks_open": sum(1 for task in open_tasks if task.parent_id is not None),
    }


# ---------------------------------------------------------------------------
# Subtasks + completion + dependencies
# ---------------------------------------------------------------------------


@router.get("/tasks/{task_id}/subtasks")
async def list_subtasks(
    task_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> list[dict[str, Any]]:
    await _owned_task(db, user.id, task_id)
    rows = list(
        (
            await db.scalars(
                select(Task).where(
                    Task.user_id == user.id, Task.parent_id == task_id, Task.status != "deleted"
                )
            )
        ).all()
    )
    return [serialize(row) for row in rows]


class SubtaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=500)
    description: str = Field("", max_length=4000)
    priority: str = Field("medium", max_length=16)
    deadline: datetime | None = None


@router.post("/tasks/{task_id}/subtasks", status_code=201)
async def create_subtask(
    task_id: uuid.UUID,
    payload: SubtaskCreate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    parent = await _owned_task(db, user.id, task_id)
    child = Task(
        user_id=user.id,
        parent_id=task_id,
        project_id=parent.project_id,
        title=payload.title.strip(),
        description=payload.description,
        priority=payload.priority,
        deadline=payload.deadline,
    )
    db.add(child)
    await db.flush()
    await audit_life(db, user.id, "productivity.subtask.created", "task", str(child.id))
    await db.commit()
    return serialize(child)


@router.post("/tasks/{task_id}/complete")
async def complete_task(
    task_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    task = await _owned_task(db, user.id, task_id)
    if task.status in COMPLETED_STATES:
        return serialize(task)
    task.status = DONE
    task.progress = 100
    task.completed_at = utcnow()
    await db.flush()

    next_task_id: str | None = None
    if (task.recurrence or "none") in {"daily", "weekly", "monthly"}:
        base = task.deadline or utcnow()
        nxt = _advance_recurrence(base, task.recurrence)
        clone = Task(
            user_id=user.id,
            project_id=task.project_id,
            parent_id=None,
            title=task.title,
            description=task.description,
            priority=task.priority,
            deadline=nxt,
            recurrence=task.recurrence,
            recurrence_rule=task.recurrence_rule,
            recurrence_next=_advance_recurrence(nxt, task.recurrence),
            tags=task.tags or [],
            estimated_minutes=task.estimated_minutes,
            source=task.source,
            meta=task.meta or {},
        )
        db.add(clone)
        await db.flush()
        next_task_id = str(clone.id)

    await audit_life(
        db,
        user.id,
        "productivity.task.completed",
        "task",
        str(task_id),
        meta={"recurrence": task.recurrence, "next_task_id": next_task_id},
    )
    await db.commit()
    result = serialize(task)
    result["next_task_id"] = next_task_id
    return result


@router.post("/tasks/{task_id}/reopen")
async def reopen_task(
    task_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    task = await _owned_task(db, user.id, task_id)
    task.status = "todo"
    task.completed_at = None
    task.progress = 0
    await db.flush()
    await audit_life(db, user.id, "productivity.task.reopened", "task", str(task_id))
    await db.commit()
    return serialize(task)


@router.post("/tasks/{task_id}/dependencies", status_code=201)
async def add_dependency(
    task_id: uuid.UUID,
    payload: dict[str, str],
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    await _owned_task(db, user.id, task_id)
    raw = payload.get("depends_on_task_id") or payload.get("depends_on")
    if not raw:
        raise ValidationFailed("depends_on_task_id is required")
    try:
        depends_on = uuid.UUID(raw)
    except ValueError as exc:
        raise ValidationFailed("depends_on_task_id must be a UUID") from exc
    await _owned_task(db, user.id, depends_on)
    if depends_on == task_id:
        raise ValidationFailed("a task cannot depend on itself")
    existing = await db.scalar(
        select(TaskDependency).where(
            TaskDependency.task_id == task_id, TaskDependency.depends_on_task_id == depends_on
        )
    )
    if existing is not None:
        return serialize(existing)
    dep = TaskDependency(user_id=user.id, task_id=task_id, depends_on_task_id=depends_on)
    db.add(dep)
    await db.flush()
    await audit_life(db, user.id, "productivity.dependency.created", "task", str(task_id))
    await db.commit()
    return serialize(dep)


@router.get("/tasks/{task_id}/dependencies")
async def list_dependencies(
    task_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> list[dict[str, Any]]:
    await _owned_task(db, user.id, task_id)
    rows = list(
        (await db.scalars(select(TaskDependency).where(TaskDependency.task_id == task_id))).all()
    )
    return [serialize(row) for row in rows]


# ---------------------------------------------------------------------------
# Habits
# ---------------------------------------------------------------------------


class HabitLogCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    habit_id: uuid.UUID
    log_date: date | None = None
    completed: bool = True
    value: float = Field(0, ge=0)
    note: str = Field("", max_length=2000)


@router.post("/habit-logs/check-in", status_code=201)
async def habit_check_in(
    payload: HabitLogCreate, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    habit = await db.scalar(
        select(Habit).where(Habit.id == payload.habit_id, Habit.user_id == user.id)
    )
    if habit is None:
        raise NotFound("habit not found")
    log_date = payload.log_date or date.today()
    existing = await db.scalar(
        select(HabitLog).where(HabitLog.habit_id == habit.id, HabitLog.log_date == log_date)
    )
    if existing is not None:
        existing.completed = payload.completed
        existing.value = payload.value
        existing.note = payload.note
        await db.flush()
        log = existing
    else:
        log = HabitLog(
            user_id=user.id,
            habit_id=habit.id,
            log_date=log_date,
            completed=payload.completed,
            value=payload.value,
            note=payload.note,
        )
        db.add(log)
        await db.flush()
    # Recompute streak for consecutive completed days ending at log_date.
    completed_days = {
        row.log_date
        for row in (
            await db.scalars(
                select(HabitLog).where(HabitLog.habit_id == habit.id, HabitLog.completed.is_(True))
            )
        ).all()
    }
    streak = 0
    cursor = log_date
    while cursor in completed_days:
        streak += 1
        cursor = cursor - timedelta(days=1)
    habit.streak = streak
    habit.best_streak = max(habit.best_streak or 0, streak)
    await db.flush()
    await audit_life(db, user.id, "productivity.habit.checkin", "habit", str(habit.id))
    await db.commit()
    return {"log": serialize(log), "streak": habit.streak, "best_streak": habit.best_streak}


async def _owned_task(db: DbSession, user_id: uuid.UUID, task_id: uuid.UUID) -> Task:
    task = await db.scalar(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    if task is None:
        raise NotFound("task not found")
    return task
