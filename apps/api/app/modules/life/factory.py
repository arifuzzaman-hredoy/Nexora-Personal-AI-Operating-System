# mypy: ignore-errors
"""Shared CRUD + API factory for Phase 4 life-management domains.

Every domain registered through :func:`register_life_domain` gets the same
contracts: strict schemas (``extra=forbid``), UUID ids, ownership scoping,
timestamps, status fields, search + filtering, audit events, memory linkage,
notification + analytics hooks, CSRF protection, and session rate limits.
Authorization is enforced per-request on ``CurrentUser`` + per-user scoping;
nothing trusts retrieved content; mutations require CSRF.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, create_model
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CsrfProtected, CurrentUser, DbSession, session_rate_limit
from app.core.config import get_settings
from app.modules.life.base import audit_life, remember

JsonScalar = Any

_TYPE_MAP: dict[str, type] = {
    "str": str,
    "string": str,
    "int": int,
    "float": float,
    "bool": bool,
    "date": date,
    "datetime": datetime,
    "time": time,
    "uuid": uuid.UUID,
    "list_str": list[str],
    "list": list[Any],
    "dict": dict[str, Any],
    "any": Any,
    "decimal": Decimal,
}


@dataclass(frozen=True, slots=True)
class FieldSpec:
    type: str = "str"
    required: bool = False
    default: Any = None
    max_length: int | None = None
    ge: float | None = None
    le: float | None = None
    pattern: str | None = None

    def pydantic_field(self, *, for_update: bool) -> tuple[Any, Any]:
        kwargs: dict[str, Any] = {}
        if self.max_length is not None:
            kwargs["max_length"] = self.max_length
        if self.ge is not None:
            kwargs["ge"] = self.ge
        if self.le is not None:
            kwargs["le"] = self.le
        if self.pattern is not None:
            kwargs["pattern"] = self.pattern
        pydantic_type = _TYPE_MAP[self.type]
        if for_update:
            return (pydantic_type | None, Field(default=None, **kwargs))  # type: ignore[operator]
        if self.required:
            return (pydantic_type, Field(..., **kwargs))
        return (pydantic_type, Field(default=self.default, **kwargs))


@dataclass(frozen=True, slots=True)
class DomainSpec:
    key: str
    prefix: str
    model: type
    domain: str
    fields: dict[str, FieldSpec]
    title_field: str = "title"
    search_fields: tuple[str, ...] = ("title",)
    memory_category: str | None = None
    memory_kind: str = "note"
    memory_sensitivity: str = "normal"
    extra_required_on_create: tuple[str, ...] = ()
    order_field: str = "created_at"
    tags: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return None  # never emit raw ciphertext
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(val) for key, val in value.items()}
    if isinstance(value, float):
        return value
    return str(value)


def serialize(obj: Any) -> dict[str, Any]:
    """Serialize a SQLAlchemy row to an owner-safe JSON projection."""
    data: dict[str, Any] = {}
    for column in obj.__table__.columns:
        attr = column.name
        key = attr
        if attr == "metadata":
            key = "metadata"
            value = getattr(obj, "meta", {})
        else:
            value = getattr(obj, attr, None)
        data[key] = _json_safe(value)
    # SQLAlchemy maps `metadata` attr to `meta`; reconstruct.
    if "metadata" not in data:
        data["metadata"] = _json_safe(getattr(obj, "meta", {}))
    return data


def _attr_for(field_name: str) -> str:
    return "meta" if field_name == "metadata" else field_name


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register_life_domain(router: APIRouter, spec: DomainSpec) -> None:
    model = spec.model
    key = spec.key
    domain = spec.domain
    title_field = spec.title_field

    # ---- schemas ---------------------------------------------------------
    base_fields = dict(spec.fields)
    base_fields.setdefault("metadata", FieldSpec(type="dict"))
    base_fields.setdefault("status", FieldSpec(type="str", default="active", max_length=32))

    create_defs: dict[str, Any] = {}
    update_defs: dict[str, Any] = {}
    for name, field_spec in base_fields.items():
        attr_name = _attr_for(name)
        if attr_name in {"id", "user_id", "created_at", "updated_at"}:
            continue
        create_defs[name] = field_spec.pydantic_field(for_update=False)
        update_defs[name] = field_spec.pydantic_field(for_update=True)

    CreateSchema = create_model(
        f"{key.title().replace('-', '').replace('_', '')}Create",
        __config__=ConfigDict(extra="forbid"),
        **create_defs,
    )
    UpdateSchema = create_model(
        f"{key.title().replace('-', '').replace('_', '')}Update",
        __config__=ConfigDict(extra="forbid"),
        **update_defs,
    )

    class OutSchema(BaseModel):
        model_config = ConfigDict(extra="allow", from_attributes=True)

        id: uuid.UUID
        user_id: uuid.UUID
        status: str = "active"
        created_at: datetime
        updated_at: datetime

    OutSchema.__name__ = f"{key.title().replace('-', '').replace('_', '')}Out"

    # FastAPI resolves string annotations against module globals (PEP 563);
    # expose per-domain generated schemas under stable local names. Route
    # decorators capture the concrete classes at registration time, so this is
    # safe across multiple domain registrations.
    globals()["CreateSchema"] = CreateSchema
    globals()["UpdateSchema"] = UpdateSchema
    globals()["OutSchema"] = OutSchema

    tag_list = list(spec.tags) or [domain]

    # ---- shared persistence ---------------------------------------------
    async def _owned(db: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID):
        row = await db.scalar(select(model).where(model.id == item_id, model.user_id == user_id))
        if row is None:
            from app.core.errors import NotFound

            raise NotFound(f"{key} not found")
        return row

    async def _apply_create(user, payload_data: dict[str, Any], db: AsyncSession):
        cleaned: dict[str, Any] = {}
        for name, value in payload_data.items():
            if name == "metadata":
                cleaned["meta"] = value or {}
            else:
                cleaned[name] = value
        if title_field in cleaned and isinstance(cleaned[title_field], str):
            cleaned[title_field] = cleaned[title_field].strip()
        obj = model(user_id=user.id, **cleaned)
        db.add(obj)
        await db.flush()
        return obj

    # ---- routes -----------------------------------------------------------
    @router.get(spec.prefix, response_model=list[OutSchema], tags=tag_list, name=f"list_{key}")
    async def list_items(
        db: DbSession,
        user: CurrentUser,
        q: str | None = Query(None, max_length=200),
        status: str | None = Query(None, max_length=32),
        category: str | None = Query(None, max_length=64),
        kind: str | None = Query(None, max_length=32),
        domain_scope: str | None = Query(None, max_length=60),
        sensitivity: str | None = Query(None, max_length=16),
        priority: str | None = Query(None, max_length=16),
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ) -> list[OutSchema]:
        stmt = select(model).where(model.user_id == user.id)
        has_status = hasattr(model, "status")
        if has_status:
            if status:
                stmt = stmt.where(model.status == status)
            else:
                stmt = stmt.where(model.status != "deleted")
        if q:
            needle = f"%{q.strip()}%"
            conditions = []
            for search_field in spec.search_fields:
                column = getattr(model, search_field, None)
                if column is not None:
                    conditions.append(column.ilike(needle))
            if conditions:
                stmt = stmt.where(or_(*conditions))
        if category and hasattr(model, "category"):
            stmt = stmt.where(model.category == category)
        if kind and hasattr(model, "kind"):
            stmt = stmt.where(model.kind == kind)
        if domain_scope and hasattr(model, "domain"):
            stmt = stmt.where(model.domain == domain_scope)
        if sensitivity and hasattr(model, "sensitivity"):
            stmt = stmt.where(model.sensitivity == sensitivity)
        if priority and hasattr(model, "priority"):
            stmt = stmt.where(model.priority == priority)
        order_column = getattr(model, spec.order_field, model.created_at)
        stmt = stmt.order_by(order_column.desc()).limit(limit).offset(offset)
        rows = list((await db.scalars(stmt)).all())
        return [OutSchema.model_validate(serialize(row)) for row in rows]

    @router.get(
        spec.prefix + "/{item_id}",
        response_model=OutSchema,
        tags=tag_list,
        name=f"get_{key}",
    )
    async def get_item(item_id: uuid.UUID, db: DbSession, user: CurrentUser) -> OutSchema:
        row = await _owned(db, user.id, item_id)
        return OutSchema.model_validate(serialize(row))

    @router.post(
        spec.prefix,
        response_model=OutSchema,
        status_code=201,
        tags=tag_list,
        name=f"create_{key}",
        dependencies=[Depends(session_rate_limit(f"life_{key}_write", 60))],
    )
    async def create_item(
        payload: CreateSchema,  # type: ignore[valid-type]
        db: DbSession,
        user: CurrentUser,
        _csrf: CsrfProtected,
    ) -> OutSchema:
        if domain == "health":
            # Explicit user consent is required before collecting health data.
            from app.modules.life.health_extra import require_health_consent

            await require_health_consent(db, user.id)
        data = payload.model_dump(exclude_unset=True)
        obj = await _apply_create(user, data, db)
        await audit_life(
            db,
            user.id,
            f"{domain}.{key}.created",
            key,
            str(obj.id),
            meta={"fields": sorted(data.keys())},
        )
        if spec.memory_category:
            title_value = getattr(obj, title_field, key) or key
            body_field = next(
                (
                    name
                    for name in ("content", "description", "body", "notes", "summary")
                    if hasattr(obj, name)
                ),
                None,
            )
            body = getattr(obj, body_field, "") if body_field else ""
            await remember(
                db,
                user,
                get_settings(),
                category=spec.memory_category,
                content=f"{title_value}: {body}".strip(": "),
                source_ref=f"{key}:{obj.id}",
                kind=spec.memory_kind,
                sensitivity=spec.memory_sensitivity,
                meta={"domain": domain, "record_id": str(obj.id)},
            )
        await db.commit()
        return OutSchema.model_validate(serialize(obj))

    @router.patch(
        spec.prefix + "/{item_id}",
        response_model=OutSchema,
        tags=tag_list,
        name=f"update_{key}",
        dependencies=[Depends(session_rate_limit(f"life_{key}_write", 60))],
    )
    async def update_item(
        item_id: uuid.UUID,
        payload: UpdateSchema,  # type: ignore[valid-type]
        db: DbSession,
        user: CurrentUser,
        _csrf: CsrfProtected,
    ) -> OutSchema:
        obj = await _owned(db, user.id, item_id)
        data = payload.model_dump(exclude_unset=True)
        for name, value in data.items():
            attr = _attr_for(name)
            if name == "metadata":
                obj.meta = value or {}
            else:
                setattr(obj, attr, value)
        if not data:
            return OutSchema.model_validate(serialize(obj))
        await db.flush()
        await audit_life(
            db,
            user.id,
            f"{domain}.{key}.updated",
            key,
            str(obj.id),
            meta={"changed": sorted(data.keys())},
        )
        await db.commit()
        return OutSchema.model_validate(serialize(obj))

    @router.delete(
        spec.prefix + "/{item_id}",
        status_code=204,
        tags=tag_list,
        name=f"delete_{key}",
        dependencies=[Depends(session_rate_limit(f"life_{key}_write", 60))],
    )
    async def delete_item(
        item_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
    ) -> None:
        obj = await _owned(db, user.id, item_id)
        if hasattr(obj, "status") and obj.status != "deleted":
            obj.status = "deleted"  # soft delete; restorable; nothing erased silently
            await db.flush()
        else:
            await db.delete(obj)
            await db.flush()
        await audit_life(db, user.id, f"{domain}.{key}.deleted", key, str(item_id))
        await db.commit()

    return None
