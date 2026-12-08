# mypy: ignore-errors
"""Personal profile + sensitive personal information with access policies."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import CsrfProtected, CurrentUser, DbSession
from app.core.config import get_settings
from app.core.crypto import SecretBox
from app.core.errors import NotFound
from app.modules.life.base import audit_life, remember
from app.modules.life.factory import serialize
from app.modules.life.models import PersonalInformation, PersonalProfile

router = APIRouter(prefix="/personal", tags=["personal"])

SENSITIVITY_LEVELS = ("normal", "private", "sensitive")


def _crypto() -> SecretBox:
    return SecretBox.from_base64(get_settings().master_key.get_secret_value(), "life")


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


class ProfileFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(None, max_length=200)
    preferred_name: str | None = Field(None, max_length=120)
    bio: str | None = Field(None, max_length=4000)
    location: str | None = Field(None, max_length=200)
    occupation: str | None = Field(None, max_length=200)
    languages: list[str] | None = None
    website: str | None = Field(None, max_length=500)
    sensitivity: str | None = Field(None, pattern="^(normal|private|sensitive)$")
    status: str | None = Field(None, max_length=32)
    metadata: dict[str, Any] | None = None


@router.get("/profile")
async def get_profile(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    row = await db.scalar(select(PersonalProfile).where(PersonalProfile.user_id == user.id))
    if row is None:
        row = PersonalProfile(user_id=user.id, sensitivity="private")
        db.add(row)
        await db.flush()
        await db.commit()
    return serialize(row)


@router.patch("/profile")
async def update_profile(
    payload: ProfileFields, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = await db.scalar(select(PersonalProfile).where(PersonalProfile.user_id == user.id))
    if row is None:
        row = PersonalProfile(user_id=user.id)
        db.add(row)
        await db.flush()
    data = payload.model_dump(exclude_unset=True)
    for name, value in data.items():
        if name == "metadata":
            row.meta = value or {}
        else:
            setattr(row, name, value)
    await db.flush()
    await audit_life(
        db,
        user.id,
        "personal.profile.updated",
        "personal_profile",
        str(row.id),
        meta={"changed": sorted(data.keys())},
    )
    await db.commit()
    return serialize(row)


# ---------------------------------------------------------------------------
# Sensitive personal information (value encrypted at rest when sensitive)
# ---------------------------------------------------------------------------


class InformationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=1, max_length=120)
    value: str = Field("", max_length=8000)
    category: str = Field("general", max_length=64)
    sensitivity: str = Field("private", pattern="^(normal|private|sensitive)$")
    source: str = Field("user", max_length=120)
    status: str = Field("active", max_length=32)
    metadata: dict[str, Any] | None = None


class InformationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str | None = Field(None, max_length=120)
    value: str | None = Field(None, max_length=8000)
    category: str | None = Field(None, max_length=64)
    sensitivity: str | None = Field(None, pattern="^(normal|private|sensitive)$")
    source: str | None = Field(None, max_length=120)
    status: str | None = Field(None, max_length=32)
    metadata: dict[str, Any] | None = None


def _info_out(
    row: PersonalInformation, *, include_value: bool, include_sensitive: bool
) -> dict[str, Any]:
    data = serialize(row)
    raw_value = row.value
    if row.sensitivity == "sensitive":
        if row.value_enc is not None and include_sensitive and include_value:
            try:
                raw_value = _crypto().decrypt_text(row.value_enc)
            except Exception:
                raw_value = ""
        else:
            raw_value = None  # sensitive values are excluded by default
    data["value"] = raw_value
    data.pop("value_enc", None)
    return data


def _apply_value(row: PersonalInformation, value: str) -> None:
    if row.sensitivity == "sensitive":
        row.value_enc = _crypto().encrypt_text(value) if value else None
        row.value = ""  # raw secret/PII not stored in plaintext for sensitive rows
    else:
        row.value = value
        row.value_enc = None


@router.get("/information")
async def list_information(
    db: DbSession,
    user: CurrentUser,
    q: str | None = Query(None, max_length=200),
    category: str | None = Query(None, max_length=64),
    sensitivity: str | None = Query(None, max_length=16),
    include_sensitive: bool = Query(False),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[dict[str, Any]]:
    stmt = select(PersonalInformation).where(
        PersonalInformation.user_id == user.id, PersonalInformation.status != "deleted"
    )
    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(
            PersonalInformation.key.ilike(needle) | PersonalInformation.value.ilike(needle)
        )
    if category:
        stmt = stmt.where(PersonalInformation.category == category)
    if sensitivity:
        stmt = stmt.where(PersonalInformation.sensitivity == sensitivity)
    if not include_sensitive:
        stmt = stmt.where(PersonalInformation.sensitivity != "sensitive")
    stmt = stmt.order_by(PersonalInformation.created_at.desc()).limit(limit).offset(offset)
    rows = list((await db.scalars(stmt)).all())
    if include_sensitive:
        await audit_life(
            db,
            user.id,
            "personal.information.list_sensitive",
            "personal_information",
            str(user.id),
            meta={"count": len(rows)},
            level=1,
        )
        await db.commit()
    return [_info_out(row, include_value=True, include_sensitive=include_sensitive) for row in rows]


@router.get("/information/{item_id}")
async def get_information(
    item_id: uuid.UUID, db: DbSession, user: CurrentUser, include_sensitive: bool = Query(False)
) -> dict[str, Any]:
    row = await db.scalar(
        select(PersonalInformation).where(
            PersonalInformation.id == item_id, PersonalInformation.user_id == user.id
        )
    )
    if row is None:
        raise NotFound("personal information not found")
    if row.sensitivity == "sensitive" and not include_sensitive:
        from app.core.errors import PermissionDenied

        await audit_life(
            db,
            user.id,
            "personal.information.read_sensitive",
            "personal_information",
            str(item_id),
            meta={"reason": "explicit_authorization_required"},
            outcome="denied",
            level=1,
        )
        await db.commit()
        raise PermissionDenied(
            "Sensitive information requires explicit authorization (include_sensitive=true)",
            code="SENSITIVE_ACCESS_REQUIRED",
        )
    return _info_out(row, include_value=True, include_sensitive=include_sensitive)


@router.post("/information", status_code=201)
async def create_information(
    payload: InformationCreate, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    row = PersonalInformation(
        user_id=user.id,
        key=payload.key.strip(),
        category=payload.category,
        sensitivity=payload.sensitivity,
        source=payload.source,
        status=payload.status,
        meta=payload.metadata or {},
    )
    _apply_value(row, payload.value)
    db.add(row)
    await db.flush()
    await audit_life(
        db,
        user.id,
        "personal.information.created",
        "personal_information",
        str(row.id),
        meta={"key": row.key, "sensitivity": row.sensitivity},
        level=1 if row.sensitivity == "sensitive" else 0,
    )
    sensitivity = (
        "sensitive"
        if row.sensitivity == "sensitive"
        else ("private" if row.sensitivity == "private" else "normal")
    )
    await remember(
        db,
        user,
        get_settings(),
        category="personal",
        content=f"{row.key}: {payload.value}" if payload.value else row.key,
        source_ref=f"personal-information:{row.id}",
        kind="fact",
        sensitivity=sensitivity,
        meta={"domain": "personal", "record_id": str(row.id)},
    )
    await db.commit()
    return _info_out(row, include_value=True, include_sensitive=False)


@router.patch("/information/{item_id}")
async def update_information(
    item_id: uuid.UUID,
    payload: InformationUpdate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    row = await db.scalar(
        select(PersonalInformation).where(
            PersonalInformation.id == item_id, PersonalInformation.user_id == user.id
        )
    )
    if row is None:
        raise NotFound("personal information not found")
    data = payload.model_dump(exclude_unset=True)
    if "key" in data and data["key"] is not None:
        row.key = data["key"].strip()
    if "category" in data and data["category"] is not None:
        row.category = data["category"]
    if "sensitivity" in data and data["sensitivity"] is not None:
        changing = data["sensitivity"] != row.sensitivity
        old_sensitive = row.sensitivity == "sensitive"
        # Recover current plaintext if we need to re-apply under new sensitivity.
        current = ""
        if old_sensitive and row.value_enc is not None:
            try:
                current = _crypto().decrypt_text(row.value_enc)
            except Exception:
                current = ""
        else:
            current = row.value
        row.sensitivity = data["sensitivity"]
        if changing:
            _apply_value(row, current)
    if "source" in data and data["source"] is not None:
        row.source = data["source"]
    if "status" in data and data["status"] is not None:
        row.status = data["status"]
    if "metadata" in data:
        row.meta = data["metadata"] or {}
    if "value" in data and data["value"] is not None:
        _apply_value(row, data["value"])
    await db.flush()
    await audit_life(
        db,
        user.id,
        "personal.information.updated",
        "personal_information",
        str(row.id),
        meta={"changed": sorted(data.keys())},
    )
    await db.commit()
    return _info_out(row, include_value=True, include_sensitive=False)


@router.delete("/information/{item_id}", status_code=204)
async def delete_information(
    item_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> None:
    row = await db.scalar(
        select(PersonalInformation).where(
            PersonalInformation.id == item_id, PersonalInformation.user_id == user.id
        )
    )
    if row is None:
        raise NotFound("personal information not found")
    await db.delete(row)
    await db.flush()
    await audit_life(
        db, user.id, "personal.information.deleted", "personal_information", str(item_id)
    )
    await db.commit()
