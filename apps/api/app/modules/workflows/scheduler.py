# mypy: ignore-errors
"""Persistent scheduler: scheduled + recurring + event-triggered workflows.

State lives in PostgreSQL (``workflow.scheduled_jobs``); nothing relies solely
on in-memory background tasks. ``run_due_jobs`` can be called by a worker, a
scheduler tick endpoint, or an optional in-process asyncio loop; each job runs
with per-job error isolation; runs are recorded as workflow executions;
missed/failed runs are visible; cancellation + pause are honored; emergency
stop (autonomy pause) halts execution.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.modules.life.base import audit_life, notify
from app.modules.workflows.models import ScheduledJob, WorkflowDefinition

# ---------------------------------------------------------------------------
# Cron (minimal 5-field parser: minute hour dom month dow; * , - / ranges)
# ---------------------------------------------------------------------------

_CRON_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 6))


def _parse_field(field: str, lo: int, hi: int) -> set[int]:
    values: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if "/" in part:
            base, _, step_raw = part.partition("/")
            try:
                step = max(1, int(step_raw))
            except ValueError:
                step = 1
        else:
            base = part
        if base in {"*", ""}:
            start, end = lo, hi
        elif "-" in base:
            start_raw, _, end_raw = base.partition("-")
            try:
                start, end = int(start_raw), int(end_raw)
            except ValueError:
                continue
        else:
            try:
                start = end = int(base)
            except ValueError:
                continue
        for value in range(start, end + 1, step):
            if lo <= value <= hi:
                values.add(value)
    return values


def _cron_match(expr: str, moment: datetime) -> bool:
    fields = expr.strip().split()
    if len(fields) != 5:
        return False
    minute = _parse_field(fields[0], *_CRON_RANGES[0])
    hour = _parse_field(fields[1], *_CRON_RANGES[1])
    dom = _parse_field(fields[2], *_CRON_RANGES[2])
    month = _parse_field(fields[3], *_CRON_RANGES[3])
    dow = _parse_field(fields[4], *_CRON_RANGES[4])
    # Python weekday Mon=0; cron Sunday=0. Convert.
    cron_dow = (moment.weekday() + 1) % 7
    return (
        moment.minute in minute
        and moment.hour in hour
        and moment.day in dom
        and moment.month in month
        and cron_dow in dow
    )


def next_cron(expr: str, after: datetime) -> datetime | None:
    """Next matching minute strictly after ``after``; scans up to 366 days."""
    candidate = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(366 * 24 * 60):
        if _cron_match(expr, candidate):
            return candidate
        candidate += timedelta(minutes=1)
    return None


# ---------------------------------------------------------------------------
# Scheduling
# ---------------------------------------------------------------------------


def _next_run(
    *,
    schedule_type: str,
    after: datetime,
    interval_seconds: int | None,
    cron: str | None,
    run_at: datetime | None,
) -> datetime | None:
    if schedule_type == "once":
        return run_at if run_at and run_at > after else None
    if schedule_type == "interval":
        seconds = int(interval_seconds or 300)
        return after + timedelta(seconds=max(30, seconds))
    if schedule_type == "cron":
        return next_cron(cron or "* * * * *", after)
    return None  # event-triggered jobs don't poll


async def create_scheduled_job(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    name: str,
    workflow_id: uuid.UUID | None = None,
    workflow_template: str | None = None,
    schedule_type: str = "interval",
    run_at: datetime | str | None = None,
    interval_seconds: int | None = None,
    cron: str | None = None,
    event_name: str | None = None,
    payload: dict[str, Any] | None = None,
    max_runs: int | None = None,
) -> ScheduledJob:
    if schedule_type not in {"once", "interval", "cron", "event"}:
        raise ValueError("schedule_type must be once | interval | cron | event")
    if schedule_type == "event" and not event_name:
        raise ValueError("event schedules require event_name")
    if schedule_type == "cron" and cron:
        # Validate expression.
        probe = next_cron(cron, utcnow())
        if probe is None:
            raise ValueError("invalid or never-matching cron expression")
    if workflow_id is not None:
        workflow = await db.scalar(
            select(WorkflowDefinition).where(
                WorkflowDefinition.id == workflow_id, WorkflowDefinition.user_id == user_id
            )
        )
        if workflow is None:
            raise ValueError("workflow not found")
    if not workflow_id and not workflow_template:
        raise ValueError("scheduled job needs workflow_id or workflow_template")

    run_at_dt: datetime | None = None
    if isinstance(run_at, str) and run_at:
        run_at_dt = datetime.fromisoformat(run_at.replace("Z", "+00:00"))
    elif isinstance(run_at, datetime):
        run_at_dt = run_at

    now = utcnow()
    if schedule_type == "once":
        next_run_at = run_at_dt or now + timedelta(minutes=1)
    elif schedule_type == "event":
        next_run_at = None
    else:
        next_run_at = _next_run(
            schedule_type=schedule_type,
            after=now,
            interval_seconds=interval_seconds,
            cron=cron,
            run_at=run_at_dt,
        )

    job = ScheduledJob(
        user_id=user_id,
        name=name,
        workflow_id=workflow_id,
        workflow_template=workflow_template,
        schedule_type=schedule_type,
        run_at=run_at_dt,
        interval_seconds=interval_seconds,
        cron=cron,
        event_name=event_name,
        payload=payload or {},
        status="active",
        next_run_at=next_run_at,
        max_runs=max_runs,
    )
    db.add(job)
    await db.flush()
    await audit_life(
        db,
        user_id,
        "schedule.created",
        "scheduled_job",
        str(job.id),
        meta={"schedule_type": schedule_type, "name": name},
    )
    return job


async def _run_job(
    db: AsyncSession,
    job: ScheduledJob,
    *,
    user,
    settings,
    trigger: str,
    extra_payload: dict[str, Any] | None = None,
) -> str:
    from app.modules.workflows.service import run_definition, run_template

    input_payload = {**(job.payload or {}), **(extra_payload or {})}
    name = job.name
    status = "completed"
    error: str | None = None
    try:
        if await _autonomy_paused(db, job.user_id):
            status = "paused"
            error = "AUTONOMY_PAUSED"
        elif job.workflow_id is not None:
            await run_definition(
                db,
                user=user,
                workflow_id=job.workflow_id,
                input=input_payload,
                settings=settings,
                trigger=trigger,
            )
        elif job.workflow_template:
            await run_template(
                db,
                user=user,
                name=job.workflow_template,
                input=input_payload,
                settings=settings,
                trigger=trigger,
            )
        else:
            status = "failed"
            error = "no workflow bound"
    except Exception as exc:
        status = "failed"
        error = type(exc).__name__ + ": " + str(exc)[:500]
        await notify(
            db,
            job.user_id,
            kind="workflow",
            title=f"Scheduled job failed: {name}",
            body=error[:500],
            domain="workflows",
            source_ref=f"scheduled_job:{job.id}",
            priority="high",
        )
    job.last_run_at = utcnow()
    job.last_status = status
    job.last_error = error
    job.run_count = (job.run_count or 0) + 1
    await audit_life(
        db,
        job.user_id,
        "schedule.run",
        "scheduled_job",
        str(job.id),
        meta={"status": status},
        outcome="allowed" if status == "completed" else "failed",
    )
    return status


async def _autonomy_paused(db: AsyncSession, user_id: uuid.UUID) -> bool:
    from app.modules.settings.models import UserSettings

    prefs = await db.get(UserSettings, user_id)
    return bool(prefs.autonomy_paused) if prefs else False


async def run_due_jobs(
    db: AsyncSession,
    *,
    user_resolver,
    settings,
    now: datetime | None = None,
    limit: int = 50,
    user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Run all due persistent jobs. ``user_resolver(user_id) -> User``."""
    now = now or utcnow()
    conditions = [
        ScheduledJob.status == "active",
        ScheduledJob.schedule_type != "event",
        ScheduledJob.next_run_at.isnot(None),
        ScheduledJob.next_run_at <= now,
        or_(ScheduledJob.max_runs.is_(None), ScheduledJob.run_count < ScheduledJob.max_runs),
    ]
    if user_id is not None:
        conditions.append(ScheduledJob.user_id == user_id)
    stmt = (
        select(ScheduledJob)
        .where(*conditions)
        .order_by(ScheduledJob.next_run_at.asc())
        .limit(max(1, min(limit, 200)))
        .with_for_update(skip_locked=True)
    )
    jobs = list((await db.scalars(stmt)).all())
    results = []
    for job in jobs:
        user = await user_resolver(job.user_id)
        if user is None:
            job.last_status = "failed"
            job.last_error = "user not found"
            job.status = "disabled"
            continue
        schedule_type = job.schedule_type
        # Compute next_run_at BEFORE running so retries don't pile up; record failure.
        next_run = _next_run(
            schedule_type=schedule_type,
            after=now,
            interval_seconds=job.interval_seconds,
            cron=job.cron,
            run_at=job.run_at,
        )
        if schedule_type == "once":
            job.status = "completed"
            job.next_run_at = None
        else:
            job.next_run_at = next_run
        status = await _run_job(db, job, user=user, settings=settings, trigger="schedule")
        if job.max_runs is not None and (job.run_count or 0) >= job.max_runs:
            job.status = "completed"
            job.next_run_at = None
        results.append({"job_id": str(job.id), "name": job.name, "status": status})
    await db.commit()
    return {"ran": len(results), "results": results}


async def trigger_event(
    db: AsyncSession, *, user, event_name: str, payload: dict[str, Any] | None = None, settings
) -> dict[str, Any]:
    """Event-triggered workflows: run active event jobs matching ``event_name``."""
    jobs = list(
        (
            await db.scalars(
                select(ScheduledJob).where(
                    ScheduledJob.user_id == user.id,
                    ScheduledJob.status == "active",
                    ScheduledJob.schedule_type == "event",
                    ScheduledJob.event_name == event_name,
                )
            )
        ).all()
    )
    results = []
    for job in jobs:
        status = await _run_job(
            db, job, user=user, settings=settings, trigger="event", extra_payload=payload
        )
        results.append({"job_id": str(job.id), "status": status})
    await db.commit()
    return {"event": event_name, "triggered": len(results), "results": results}


async def list_scheduled_jobs(
    db: AsyncSession, *, user_id: uuid.UUID, status: str | None = None, limit: int = 50
) -> list[ScheduledJob]:
    stmt = select(ScheduledJob).where(ScheduledJob.user_id == user_id)
    if status:
        stmt = stmt.where(ScheduledJob.status == status)
    stmt = stmt.order_by(ScheduledJob.created_at.desc()).limit(max(1, min(limit, 100)))
    return list((await db.scalars(stmt)).all())


async def set_scheduled_job_status(
    db: AsyncSession, *, user_id: uuid.UUID, job_id: uuid.UUID, status: str
) -> ScheduledJob:
    job = await db.scalar(
        select(ScheduledJob).where(ScheduledJob.id == job_id, ScheduledJob.user_id == user_id)
    )
    if job is None:
        from app.core.errors import NotFound

        raise NotFound("scheduled job not found")
    if status not in {"active", "paused", "disabled", "completed", "cancelled"}:
        raise ValueError("invalid status")
    job.status = status
    if status == "active":
        if job.schedule_type == "interval":
            job.next_run_at = utcnow() + timedelta(
                seconds=max(30, int(job.interval_seconds or 300))
            )
        elif job.schedule_type == "cron":
            job.next_run_at = next_cron(job.cron or "* * * * *", utcnow())
        elif job.schedule_type == "once" and job.run_at and job.run_at > utcnow():
            job.next_run_at = job.run_at
    await db.flush()
    return job


# ---------------------------------------------------------------------------
# Optional in-process scheduler worker (persistent state is the source of truth)
# ---------------------------------------------------------------------------


class SchedulerWorker:
    def __init__(self, *, interval_seconds: float = 30.0) -> None:
        self.interval_seconds = interval_seconds
        self._task: Any = None
        self._stop = False

    async def start(self, *, settings) -> None:
        import asyncio

        from app.db.session import get_session_factory
        from app.modules.users.models import User

        async def user_resolver(user_id):
            factory = get_session_factory()
            async with factory() as session:
                user = await session.get(User, user_id)
                if user is not None:
                    session.expunge(user)
                return user

        async def loop() -> None:
            while not self._stop:
                try:
                    factory = get_session_factory()
                    async with factory() as session:
                        await run_due_jobs(
                            session, user_resolver=user_resolver, settings=settings
                        )
                        # Proactive monitoring is a separate, owner-opt-in flag:
                        # it creates suggestions/notifications only, never actions.
                        if getattr(settings, "enable_proactive_scan", False):
                            from sqlalchemy import select

                            from app.modules.proactive import service as proactive
                            from app.modules.users.models import User as UserModel

                            owners = list((await session.scalars(select(UserModel))).all())
                            for owner in owners:
                                await proactive.scan(session, user=owner, settings=settings)
                        await session.commit()
                except Exception:  # noqa: S110
                    pass
                await asyncio.sleep(self.interval_seconds)

        self._task = asyncio.create_task(loop())

    async def stop(self) -> None:
        self._stop = True
        if self._task is not None:
            self._task.cancel()
