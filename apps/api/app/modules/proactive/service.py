# mypy: ignore-errors
"""Proactive intelligence: actionable suggestions, separated from executed actions.

Scans recorded data for: upcoming deadlines, overdue tasks, stalled projects,
conflicting schedules, failed integrations, incomplete goals, unusual AI usage
or costs. Suggestions are *proposals*; nothing here converts a suggestion into
a high-impact action; nothing silently executes. Notifications are created for
new suggestions (in-app only). No invented data.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.modules.life.base import notify
from app.modules.life.models import Goal, Project, Reminder, Task
from app.modules.workflows.models import ProactiveSuggestion

PRIORITIES = ("low", "normal", "high", "urgent")

# --- Step 5: opt-in Telegram delivery of high/urgent suggestions ------------
# Delivery requires ALL of: deployment config on, per-user preference on, a
# linked Telegram chat, and (when set) outside the user's quiet hours. The
# preference is a user-sourced memory row (same pattern as the SOUL preset),
# so no migration is needed. Suggestions remain proposals only — a Telegram
# message never approves or executes anything.
_DELIVERY_SOURCE_ID = "proactive-telegram-delivery"
_DELIVERY_CAP_PER_SCAN = 5
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DEFAULT_DELIVERY_PREFERENCE: dict[str, Any] = {
    "enabled": False,
    "quiet_start": None,
    "quiet_end": None,
}


def _valid_hhmm(value: Any) -> bool:
    return isinstance(value, str) and bool(_TIME_RE.match(value.strip()))


def _hhmm_to_minutes(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def _in_quiet_hours(pref: dict[str, Any], *, now, timezone_name: str | None) -> bool:
    start = pref.get("quiet_start")
    end = pref.get("quiet_end")
    if not _valid_hhmm(start) or not _valid_hhmm(end) or start == end:
        return False
    try:
        local = now.astimezone(ZoneInfo(timezone_name or "UTC"))
    except Exception:  # unknown zone falls back to UTC
        local = now.astimezone(UTC)
    current = local.hour * 60 + local.minute
    start_minutes = _hhmm_to_minutes(str(start))
    end_minutes = _hhmm_to_minutes(str(end))
    if start_minutes < end_minutes:
        return start_minutes <= current < end_minutes
    return current >= start_minutes or current < end_minutes


async def _find_delivery_item(db: AsyncSession, user_id: uuid.UUID):
    from app.modules.memory.models import MemoryItem

    return await db.scalar(
        select(MemoryItem)
        .where(
            MemoryItem.user_id == user_id,
            MemoryItem.category == "preferences",
            MemoryItem.kind == "preference",
            MemoryItem.source_id == _DELIVERY_SOURCE_ID,
            MemoryItem.status == "active",
        )
        .order_by(MemoryItem.created_at.desc())
        .limit(1)
    )


async def get_delivery_preference(db: AsyncSession, *, user_id: uuid.UUID) -> dict[str, Any]:
    item = await _find_delivery_item(db, user_id)
    if item is None:
        return dict(DEFAULT_DELIVERY_PREFERENCE)
    meta = item.metadata_ if isinstance(item.metadata_, dict) else {}
    if not meta and item.content:
        try:
            parsed = json.loads(item.content)
            meta = parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            meta = {}
    return {
        "enabled": meta.get("enabled") is True,
        "quiet_start": meta.get("quiet_start") if _valid_hhmm(meta.get("quiet_start")) else None,
        "quiet_end": meta.get("quiet_end") if _valid_hhmm(meta.get("quiet_end")) else None,
    }


async def set_delivery_preference(
    db: AsyncSession,
    settings,
    user,
    *,
    enabled: bool,
    quiet_start: str | None,
    quiet_end: str | None,
) -> dict[str, Any]:
    for label, value in (("quiet_start", quiet_start), ("quiet_end", quiet_end)):
        if value is not None and not _valid_hhmm(value):
            raise ValueError(f"{label} must be HH:MM (24h) or null")
    from app.ai.embeddings import resolve_embedding_provider
    from app.modules.memory.service import MemoryService

    provider = await resolve_embedding_provider(db, settings)
    service = MemoryService(db, user=user, settings=settings, provider=provider)
    metadata: dict[str, Any] = {
        "proactive_delivery": True,
        "enabled": bool(enabled),
        "quiet_start": quiet_start,
        "quiet_end": quiet_end,
    }
    content = json.dumps(metadata)
    existing = await _find_delivery_item(db, user.id)
    if existing is not None:
        await service.update(existing.id, content=content, metadata=metadata)
    else:
        await service.create(
            category="preferences",
            content=content,
            kind="preference",
            source_type="user",
            source_id=_DELIVERY_SOURCE_ID,
            metadata=metadata,
        )
    return await get_delivery_preference(db, user_id=user.id)


async def deliver_suggestion_telegram(
    db: AsyncSession, *, settings, user, suggestion
) -> dict[str, Any]:
    """Best-effort opt-in Telegram delivery; never raises, never executes."""
    outcome: dict[str, Any] = {"attempted": False, "sent": False, "detail": ""}
    if settings is None or not getattr(settings, "proactive_telegram_delivery_enabled", False):
        outcome["detail"] = "disabled_by_config"
        return outcome
    pref = await get_delivery_preference(db, user_id=user.id)
    if not pref["enabled"]:
        outcome["detail"] = "disabled_by_user_preference"
        return outcome
    from app.modules.settings.models import UserSettings

    prefs = await db.get(UserSettings, user.id)
    timezone_name = prefs.timezone if prefs is not None else "UTC"
    if _in_quiet_hours(pref, now=utcnow(), timezone_name=timezone_name):
        outcome["detail"] = "quiet_hours"
        return outcome
    from app.modules.integrations import telegram_service

    link = await telegram_service.get_link_for_user(db, user_id=user.id)
    if link is None:
        outcome["detail"] = "no_linked_telegram_chat"
        return outcome
    text = (
        f"🔔 NEXORA Proactive Care ({str(suggestion.priority).upper()})\n"
        f"{suggestion.title}\n"
        "Approval is required in NEXORA before anything is done. "
        "Open NEXORA → Jarvis → Proactive Care to review."
    )
    outcome["attempted"] = True
    try:
        ok, detail = await telegram_service.send_telegram_message(
            db, settings=settings, user_id=user.id, text=text
        )
    except Exception as exc:  # delivery must never break a scan
        outcome["detail"] = f"send_error:{type(exc).__name__}"
        return outcome
    outcome["sent"] = bool(ok)
    outcome["detail"] = detail
    return outcome


async def _emit(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    kind: str,
    title: str,
    description: str,
    priority: str,
    domain: str,
    source_ref: str | None,
    suggested_action: dict[str, Any],
    deliveries: list[dict[str, Any]] | None = None,
    settings=None,
    user=None,
) -> ProactiveSuggestion | None:
    # De-duplicate on kind + source_ref + open status.
    if source_ref:
        existing = await db.scalar(
            select(ProactiveSuggestion).where(
                ProactiveSuggestion.user_id == user_id,
                ProactiveSuggestion.kind == kind,
                ProactiveSuggestion.source_ref == source_ref,
                ProactiveSuggestion.status == "open",
            )
        )
        if existing is not None:
            return None
    row = ProactiveSuggestion(
        user_id=user_id,
        kind=kind,
        title=title[:300],
        description=description[:2000],
        priority=priority if priority in PRIORITIES else "normal",
        domain=domain,
        source_ref=source_ref,
        suggested_action=suggested_action,
        status="open",
    )
    db.add(row)
    await db.flush()
    await notify(
        db,
        user_id,
        kind="proactive",
        title=title[:300],
        body=description[:1000],
        domain=domain,
        source_ref=f"proactive:{row.id}",
        priority="high" if priority in {"high", "urgent"} else "normal",
        meta={
            "kind": kind,
            "suggested_action": suggested_action,
            "separated_from_executed_actions": True,
        },
    )
    # Step 5 opt-in Telegram delivery for newly created high/urgent items only
    # (duplicates return early above, so nothing is ever re-sent).
    if deliveries is not None and priority in {"high", "urgent"}:
        if len(deliveries) >= _DELIVERY_CAP_PER_SCAN:
            deliveries.append(
                {
                    "suggestion_id": str(row.id),
                    "priority": priority,
                    "attempted": False,
                    "sent": False,
                    "detail": "delivery_cap_reached",
                }
            )
        else:
            try:
                outcome = await deliver_suggestion_telegram(
                    db, settings=settings, user=user, suggestion=row
                )
            except Exception as exc:  # never break the scan
                outcome = {
                    "attempted": False,
                    "sent": False,
                    "detail": f"delivery_error:{type(exc).__name__}",
                }
            deliveries.append(
                {"suggestion_id": str(row.id), "priority": priority, **outcome}
            )
    return row


async def scan(db: AsyncSession, *, user, settings=None) -> dict[str, Any]:
    user_id = user.id
    now = utcnow()
    today = now.date()
    created: list[str] = []
    kinds_scanned: list[str] = []
    deliveries: list[dict[str, Any]] = []

    async def emit(db, **kwargs: Any) -> ProactiveSuggestion | None:
        return await _emit(
            db, deliveries=deliveries, settings=settings, user=user, **kwargs
        )

    # --- overdue + upcoming tasks -----------------------------------------
    kinds_scanned.append("overdue_tasks")
    tasks = list(
        (
            await db.scalars(select(Task).where(Task.user_id == user_id, Task.status != "deleted"))
        ).all()
    )
    open_tasks = [
        t for t in tasks if t.status not in {"done", "completed", "cancelled", "canceled"}
    ]
    for task in open_tasks:
        if task.deadline and task.deadline < now:
            days_late = (now - task.deadline).days
            result = await emit(
                db,
                user_id=user_id,
                kind="overdue_task",
                title=f"Overdue: {task.title}",
                description=f"Recorded deadline {task.deadline.isoformat()} passed ({days_late} day(s) late); task still open.",  # noqa: E501
                priority="high" if days_late >= 3 else "normal",
                domain="productivity",
                source_ref=f"task:{task.id}",
                suggested_action={
                    "tool": "productivity.complete_task",
                    "args": {"task_id": str(task.id)},
                    "requires_approval": True,
                    "note": "Suggestion only; nothing executed.",
                },
            )
            if result:
                created.append(str(result.id))
    kinds_scanned.append("upcoming_deadlines")
    horizon = now + timedelta(days=3)
    for task in open_tasks:
        if task.deadline and now < task.deadline <= horizon:
            result = await emit(
                db,
                user_id=user_id,
                kind="upcoming_deadline",
                title=f"Upcoming: {task.title}",
                description=f"Recorded deadline {task.deadline.isoformat()} is within 3 days.",
                priority="normal",
                domain="productivity",
                source_ref=f"task-upcoming:{task.id}",
                suggested_action={"note": "Review readiness; no action taken."},
            )
            if result:
                created.append(str(result.id))

    # --- conflicting schedules --------------------------------------------
    kinds_scanned.append("scheduled_reminders")
    reminders = list(
        (
            await db.scalars(
                select(Reminder).where(Reminder.user_id == user_id, Reminder.status != "deleted")
            )
        ).all()
    )
    for reminder in reminders:
        remind_at = reminder.remind_at
        if remind_at.tzinfo is None:
            remind_at = remind_at.replace(tzinfo=now.tzinfo)
        if reminder.status in {"done", "completed", "dismissed"} or remind_at > horizon:
            continue
        overdue_reminder = remind_at < now
        result = await emit(
            db,
            user_id=user_id,
            kind="reminder_overdue" if overdue_reminder else "reminder_due_soon",
            title=f"Reminder: {reminder.title}",
            description=f"Recorded reminder time {remind_at.isoformat()}; reminder still recorded.",
            priority="high" if overdue_reminder else "normal",
            domain="productivity",
            source_ref=f"reminder:{reminder.id}",
            suggested_action={"note": "Review + mark done or reschedule; nothing moved or sent."},
        )
        if result:
            created.append(str(result.id))

    kinds_scanned.append("conflicting_schedules")
    dated = sorted([t for t in open_tasks if t.deadline], key=lambda t: t.deadline or horizon)
    conflicts_emitted = 0
    for first, second in zip(dated, dated[1:]):  # noqa: B905,RUF007
        if (
            first.deadline
            and second.deadline
            and second.deadline - first.deadline < timedelta(minutes=30)
        ):
            result = await emit(
                db,
                user_id=user_id,
                kind="schedule_conflict",
                title="Conflicting schedules",
                description=f"'{first.title}' and '{second.title}' deadlines are less than 30 minutes apart.",  # noqa: E501
                priority="normal",
                domain="productivity",
                source_ref=f"conflict:{first.id}:{second.id}",
                suggested_action={"note": "Review + reschedule; nothing moved."},
            )
            if result:
                created.append(str(result.id))
                conflicts_emitted += 1
            if conflicts_emitted >= 5:
                break

    # --- stalled projects ---------------------------------------------------
    kinds_scanned.append("stalled_projects")
    projects = list(
        (
            await db.scalars(
                select(Project).where(Project.user_id == user_id, Project.status != "deleted")
            )
        ).all()
    )
    stall_cutoff = now - timedelta(days=14)
    for project in projects:
        if project.status in {"done", "completed", "archived"}:
            continue
        last_touch = project.updated_at
        if project.target_date and project.target_date < today:
            result = await emit(
                db,
                user_id=user_id,
                kind="stalled_project",
                title=f"Overdue project: {project.name}",
                description=f"Recorded target date {project.target_date.isoformat()} passed; progress {project.progress or 0}%.",  # noqa: E501
                priority="high",
                domain="projects",
                source_ref=f"project-overdue:{project.id}",
                suggested_action={"note": "Review scope + reschedule; nothing changed."},
            )
            if result:
                created.append(str(result.id))
            continue
        if last_touch is not None:
            lt = last_touch if last_touch.tzinfo else last_touch.replace(tzinfo=now.tzinfo)
            if lt < stall_cutoff and (project.progress or 0) < 100:
                result = await emit(
                    db,
                    user_id=user_id,
                    kind="stalled_project",
                    title=f"Stalled project: {project.name}",
                    description=f"No recorded changes for 14+ days; progress {project.progress or 0}%.",  # noqa: E501
                    priority="normal",
                    domain="projects",
                    source_ref=f"project-stalled:{project.id}",
                    suggested_action={"note": "Identify next concrete step; nothing executed."},
                )
                if result:
                    created.append(str(result.id))

    # --- incomplete goals ---------------------------------------------------
    kinds_scanned.append("incomplete_goals")
    goals = list(
        (
            await db.scalars(select(Goal).where(Goal.user_id == user_id, Goal.status != "deleted"))
        ).all()
    )
    for goal in goals:
        if goal.status == "done" or (goal.progress or 0) >= 100:
            continue
        if goal.target_date:
            if goal.target_date < today:
                result = await emit(
                    db,
                    user_id=user_id,
                    kind="incomplete_goal",
                    title=f"Overdue goal: {goal.title}",
                    description=f"Recorded target date {goal.target_date.isoformat()} passed; progress {goal.progress or 0}%.",  # noqa: E501
                    priority="high",
                    domain="goals",
                    source_ref=f"goal-overdue:{goal.id}",
                    suggested_action={
                        "note": "Review + adjust realistic next actions; nothing executed."
                    },
                )
                if result:
                    created.append(str(result.id))
            elif goal.target_date <= today + timedelta(days=7):
                result = await emit(
                    db,
                    user_id=user_id,
                    kind="incomplete_goal",
                    title=f"Goal due soon: {goal.title}",
                    description=f"Recorded target date {goal.target_date.isoformat()}; progress {goal.progress or 0}%.",  # noqa: E501
                    priority="normal",
                    domain="goals",
                    source_ref=f"goal-due:{goal.id}",
                    suggested_action={"note": "Identify realistic next actions; nothing executed."},
                )
                if result:
                    created.append(str(result.id))

    # --- failed integrations -------------------------------------------------
    kinds_scanned.append("failed_integrations")
    from app.modules.integrations.models import IntegrationConnection

    integrations = list(
        (
            await db.scalars(
                select(IntegrationConnection).where(IntegrationConnection.user_id == user_id)
            )
        ).all()
    )
    for connection in integrations:
        if (
            connection.status == "error"
            or connection.last_health_status == "error"
            or connection.last_error
        ):
            result = await emit(
                db,
                user_id=user_id,
                kind="failed_integration",
                title=f"Integration issue: {connection.provider}",
                description=f"Recorded error state for {connection.provider}; last error recorded. Check health + reconnect.",  # noqa: E501
                priority="high",
                domain="integrations",
                source_ref=f"integration:{connection.id}",
                suggested_action={
                    "note": "Run health check / reconnect; no credentials in suggestion."
                },
            )
            if result:
                created.append(str(result.id))

    # --- unusual AI usage or costs ------------------------------------------
    kinds_scanned.append("unusual_ai_usage_or_costs")
    try:
        from app.modules.ai.models import AgentRun, LLMCall

        week_ago = now - timedelta(days=7)
        day_ago = now - timedelta(days=1)
        calls_week = list(
            (
                await db.scalars(
                    select(LLMCall)
                    .join(AgentRun, LLMCall.run_id == AgentRun.id)
                    .where(AgentRun.user_id == user_id, LLMCall.created_at >= week_ago)
                )
            ).all()
        )
        cost_day = sum(
            (call.cost_usd for call in calls_week if call.created_at >= day_ago), Decimal("0")
        )
        cost_week = sum((call.cost_usd for call in calls_week), Decimal("0"))
        if calls_week:
            avg_daily = cost_week / Decimal(7)
            if cost_day > 0 and avg_daily > 0 and cost_day > avg_daily * Decimal("3"):
                result = await emit(
                    db,
                    user_id=user_id,
                    kind="unusual_ai_cost",
                    title="Unusual AI usage or cost",
                    description=f"Recorded AI cost today ({cost_day}) is more than 3x your 7-day daily average ({avg_daily:.4f}).",  # noqa: E501
                    priority="high",
                    domain="ai",
                    source_ref=f"ai-cost-spike:{today.isoformat()}",
                    suggested_action={
                        "note": "Review AI usage + cost dashboard; no spending changed."
                    },
                )
                if result:
                    created.append(str(result.id))
    except Exception:  # noqa: S110
        pass

    await db.flush()
    return {
        "scanned": kinds_scanned,
        "new_suggestions": len(created),
        "suggestion_ids": created,
        "telegram_deliveries": deliveries,
        "telegram_sent": sum(1 for item in deliveries if item.get("sent")),
        "note": "Suggestions are separated from executed actions; nothing high-impact was executed.",  # noqa: E501
        "scanned_at": now.isoformat(),
    }


async def list_suggestions(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    status: str | None = None,
    kind: str | None = None,
    limit: int = 50,
) -> list[ProactiveSuggestion]:
    stmt = select(ProactiveSuggestion).where(ProactiveSuggestion.user_id == user_id)
    if status:
        stmt = stmt.where(ProactiveSuggestion.status == status)
    if kind:
        stmt = stmt.where(ProactiveSuggestion.kind == kind)
    stmt = stmt.order_by(ProactiveSuggestion.created_at.desc()).limit(max(1, min(limit, 100)))
    return list((await db.scalars(stmt)).all())


async def update_suggestion_status(
    db: AsyncSession, *, user_id: uuid.UUID, suggestion_id: uuid.UUID, status: str
) -> ProactiveSuggestion:
    row = await db.scalar(
        select(ProactiveSuggestion).where(
            ProactiveSuggestion.id == suggestion_id, ProactiveSuggestion.user_id == user_id
        )
    )
    if row is None:
        from app.core.errors import NotFound

        raise NotFound("suggestion not found")
    if status not in {"open", "dismissed", "acted", "expired"}:
        raise ValueError("invalid status")
    row.status = status
    await db.flush()
    return row
