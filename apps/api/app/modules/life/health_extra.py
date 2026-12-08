# mypy: ignore-errors
"""Health extras: explicit consent, encrypted wellness journal, summaries.

Health information is highly sensitive. Requirements enforced here:

* explicit user consent before collecting health records;
* encryption at rest for free-text notes;
* restricted retrieval (owner-only; sensitive memory excluded from generic
  retrieval; no cross-domain exposure);
* no unnecessary logging (audit meta carries no clinical content);
* NEXORA does not present itself as a medical professional and never invents
  medical conclusions. Nothing here diagnoses, treats, or prescribes.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.deps import CsrfProtected, CurrentUser, DbSession
from app.core.config import get_settings
from app.core.crypto import SecretBox
from app.core.errors import NotFound, PermissionDenied
from app.db.base import utcnow
from app.modules.life.base import audit_life
from app.modules.life.factory import serialize
from app.modules.life.models import (
    ActivityTracking,
    ExerciseRecord,
    FitnessGoal,
    HealthConsent,
    NutritionRecord,
    SleepRecord,
    WaterTracking,
    WellnessJournal,
)

router = APIRouter(prefix="/health", tags=["health"])


def _crypto() -> SecretBox:
    return SecretBox.from_base64(get_settings().master_key.get_secret_value(), "life-health")


async def require_health_consent(db: DbSession, user_id: uuid.UUID) -> HealthConsent:
    row = await db.scalar(select(HealthConsent).where(HealthConsent.user_id == user_id))
    if row is None or row.consented_at is None or row.revoked_at is not None:
        raise PermissionDenied(
            "Explicit user consent is required before collecting health information",
            code="HEALTH_CONSENT_REQUIRED",
        )
    return row


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: list[str] = Field(default_factory=list)
    consent: bool = True


@router.get("/consent")
async def get_consent(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    row = await db.scalar(select(HealthConsent).where(HealthConsent.user_id == user.id))
    if row is None:
        return {"consented": False, "scope": [], "consented_at": None, "revoked_at": None}
    return {
        "consented": bool(row.consented_at and not row.revoked_at),
        "scope": row.scope or [],
        "consented_at": row.consented_at.isoformat() if row.consented_at else None,
        "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
    }


@router.post("/consent")
async def grant_consent(
    payload: ConsentRequest, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await db.scalar(select(HealthConsent).where(HealthConsent.user_id == user.id))
    if row is None:
        row = HealthConsent(user_id=user.id)
        db.add(row)
        await db.flush()
    if payload.consent:
        row.consented_at = utcnow()
        row.revoked_at = None
        row.scope = payload.scope or ["health"]
    else:
        row.revoked_at = utcnow()
    await db.flush()
    await audit_life(
        db,
        user.id,
        "health.consent.updated",
        "health_consent",
        str(row.id),
        meta={"consented": payload.consent, "scope": row.scope or []},
        level=1,
    )
    await db.commit()
    return await get_consent(db, user)


@router.post("/consent/revoke")
async def revoke_consent(db: DbSession, user: CurrentUser, _csrf: CsrfProtected) -> dict[str, Any]:
    row = await db.scalar(select(HealthConsent).where(HealthConsent.user_id == user.id))
    if row is not None:
        row.revoked_at = utcnow()
        await db.flush()
        await audit_life(
            db, user.id, "health.consent.revoked", "health_consent", str(row.id), level=1
        )
        await db.commit()
    return await get_consent(db, user)


# ---------------------------------------------------------------------------
# Encrypted wellness journal
# ---------------------------------------------------------------------------


class WellnessJournalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_date: date | None = None
    mood: int = Field(0, ge=0, le=5)
    energy: int = Field(0, ge=0, le=5)
    stress: int = Field(0, ge=0, le=5)
    notes: str | None = Field(None, max_length=8000)
    status: str = Field("active", max_length=32)
    metadata: dict[str, Any] | None = None


class WellnessJournalUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_date: date | None = None
    mood: int | None = Field(None, ge=0, le=5)
    energy: int | None = Field(None, ge=0, le=5)
    stress: int | None = Field(None, ge=0, le=5)
    notes: str | None = Field(None, max_length=8000)
    status: str | None = Field(None, max_length=32)
    metadata: dict[str, Any] | None = None


def _journal_out(row: WellnessJournal, *, include_notes: bool = True) -> dict[str, Any]:
    data = serialize(row)
    data.pop("notes_enc", None)
    notes = ""
    if include_notes and row.notes_enc:
        try:
            notes = _crypto().decrypt_text(row.notes_enc)
        except Exception:
            notes = ""
    data["notes"] = notes
    return data


@router.get("/journal")
async def list_journal(
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[dict[str, Any]]:
    await require_health_consent(db, user.id)
    rows = list(
        (
            await db.scalars(
                select(WellnessJournal)
                .where(WellnessJournal.user_id == user.id, WellnessJournal.status != "deleted")
                .order_by(WellnessJournal.entry_date.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return [_journal_out(row) for row in rows]


@router.post("/journal", status_code=201)
async def create_journal(
    payload: WellnessJournalCreate, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    await require_health_consent(db, user.id)
    row = WellnessJournal(
        user_id=user.id,
        entry_date=payload.entry_date or date.today(),
        mood=payload.mood,
        energy=payload.energy,
        stress=payload.stress,
        status=payload.status,
        meta=payload.metadata or {},
        notes_enc=_crypto().encrypt_text(payload.notes) if payload.notes else None,
    )
    db.add(row)
    await db.flush()
    # Audit meta deliberately carries no clinical content.
    await audit_life(
        db, user.id, "health.journal.created", "wellness_journal", str(row.id), level=1
    )
    await db.commit()
    return _journal_out(row)


@router.patch("/journal/{item_id}")
async def update_journal(
    item_id: uuid.UUID,
    payload: WellnessJournalUpdate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    await require_health_consent(db, user.id)
    row = await db.scalar(
        select(WellnessJournal).where(
            WellnessJournal.id == item_id, WellnessJournal.user_id == user.id
        )
    )
    if row is None:
        raise NotFound("wellness journal entry not found")
    data = payload.model_dump(exclude_unset=True)
    if "notes" in data:
        notes = data.pop("notes")
        row.notes_enc = _crypto().encrypt_text(notes) if notes else None
    if "metadata" in data:
        row.meta = data.pop("metadata") or {}
    for name, value in data.items():
        if value is not None:
            setattr(row, name, value)
    await db.flush()
    await audit_life(
        db, user.id, "health.journal.updated", "wellness_journal", str(item_id), level=1
    )
    await db.commit()
    return _journal_out(row)


@router.delete("/journal/{item_id}", status_code=204)
async def delete_journal(
    item_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> None:
    await require_health_consent(db, user.id)
    row = await db.scalar(
        select(WellnessJournal).where(
            WellnessJournal.id == item_id, WellnessJournal.user_id == user.id
        )
    )
    if row is None:
        raise NotFound("wellness journal entry not found")
    await db.delete(row)
    await db.flush()
    await audit_life(
        db, user.id, "health.journal.deleted", "wellness_journal", str(item_id), level=1
    )
    await db.commit()


# ---------------------------------------------------------------------------
# Summaries (calculations are explicit; nothing is invented or diagnosed)
# ---------------------------------------------------------------------------


@router.get("/summary")
async def health_summary(
    db: DbSession, user: CurrentUser, days: int = Query(7, ge=1, le=365)
) -> dict[str, Any]:
    await require_health_consent(db, user.id)
    since = utcnow() - timedelta(days=days)
    since_date = date.today() - timedelta(days=days)

    exercise_minutes = int(
        await db.scalar(
            select(func.coalesce(func.sum(ExerciseRecord.duration_minutes), 0)).where(
                ExerciseRecord.user_id == user.id, ExerciseRecord.occurred_at >= since
            )
        )
        or 0
    )
    workouts = int(
        await db.scalar(
            select(func.count())
            .select_from(ExerciseRecord)
            .where(ExerciseRecord.user_id == user.id, ExerciseRecord.occurred_at >= since)
        )
        or 0
    )
    active_minutes = int(
        await db.scalar(
            select(func.coalesce(func.sum(ActivityTracking.duration_minutes), 0)).where(
                ActivityTracking.user_id == user.id, ActivityTracking.occurred_at >= since
            )
        )
        or 0
    )
    total_steps = int(
        await db.scalar(
            select(func.coalesce(func.sum(ActivityTracking.steps), 0)).where(
                ActivityTracking.user_id == user.id, ActivityTracking.occurred_at >= since
            )
        )
        or 0
    )
    water_ml = int(
        await db.scalar(
            select(func.coalesce(func.sum(WaterTracking.amount_ml), 0)).where(
                WaterTracking.user_id == user.id, WaterTracking.consumed_at >= since
            )
        )
        or 0
    )
    calories_in = float(
        await db.scalar(
            select(func.coalesce(func.sum(NutritionRecord.calories), 0)).where(
                NutritionRecord.user_id == user.id, NutritionRecord.consumed_at >= since
            )
        )
        or 0
    )
    sleep_rows = list(
        (
            await db.scalars(
                select(SleepRecord).where(
                    SleepRecord.user_id == user.id, SleepRecord.sleep_start >= since
                )
            )
        ).all()
    )
    sleep_minutes = sum(row.duration_minutes for row in sleep_rows)
    sleep_entries = len(sleep_rows)
    goals = list(
        (
            await db.scalars(
                select(FitnessGoal).where(
                    FitnessGoal.user_id == user.id, FitnessGoal.status != "deleted"
                )
            )
        ).all()
    )
    goals_on_track = sum(
        1
        for goal in goals
        if goal.target_value and float(goal.current_value) >= float(goal.target_value)
    )
    journal_entries = int(
        await db.scalar(
            select(func.count())
            .select_from(WellnessJournal)
            .where(WellnessJournal.user_id == user.id, WellnessJournal.entry_date >= since_date)
        )
        or 0
    )
    return {
        "period_days": days,
        "calculation_definitions": {
            "exercise_minutes": "sum of exercise_records.duration_minutes in period",
            "workouts": "count of exercise_records in period",
            "active_minutes": "sum of activity_tracking.duration_minutes in period",
            "steps": "sum of activity_tracking.steps in period",
            "water_ml": "sum of water_tracking.amount_ml in period",
            "calories_in": "sum of nutrition_records.calories in period",
            "sleep_minutes": "sum of sleep_records.duration_minutes in period",
            "sleep_entries": "count of sleep_records in period",
            "sleep_avg_minutes_per_night": "sleep_minutes / sleep_entries when sleep_entries > 0",
            "goals_on_track": "fitness_goals where current_value >= target_value and target_value > 0",  # noqa: E501
        },
        "exercise_minutes": exercise_minutes,
        "workouts": workouts,
        "active_minutes": active_minutes,
        "steps": total_steps,
        "water_ml": water_ml,
        "calories_in": calories_in,
        "sleep_minutes": sleep_minutes,
        "sleep_entries": sleep_entries,
        "sleep_avg_minutes_per_night": round(sleep_minutes / sleep_entries, 1)
        if sleep_entries
        else None,
        "goals_total": len(goals),
        "goals_on_track": goals_on_track,
        "journal_entries": journal_entries,
        "disclaimer": (
            "Summaries reflect only recorded data. NEXORA is not a medical "
            "professional and invents no medical conclusions."
        ),
        "generated_at": datetime.now().isoformat(),
    }
