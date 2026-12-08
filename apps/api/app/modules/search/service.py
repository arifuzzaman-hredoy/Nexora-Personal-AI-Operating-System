# mypy: ignore-errors
"""Global search across all life domains + memory + knowledge + workflows.

Owner-scoped. Sensitive-sensitivity records are excluded by default. Search
results are untrusted content; they grant nothing. No cross-domain exposure;
no cross-user access. Results carry source type + record id + domain + snippet.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.life.models import (
    AcademicNote,
    Course,
    Goal,
    KnowledgeDocument,
    LifeEvent,
    PersonalNote,
    Project,
    RelationshipContact,
    Skill,
    Task,
)


def _snippet(text: str | None, length: int = 240) -> str:
    value = (text or "").strip()
    return value[:length]


async def global_search(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    q: str,
    domain: str | None = None,
    include_sensitive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    query = q.strip()
    if not query:
        return {"query": q, "count": 0, "results": []}
    needle = f"%{query}%"
    results: list[dict[str, Any]] = []

    def wanted(name: str) -> bool:
        return domain is None or domain == name

    if wanted("personal"):
        stmt = select(PersonalNote).where(
            PersonalNote.user_id == user_id,
            PersonalNote.status != "deleted",
            or_(PersonalNote.title.ilike(needle), PersonalNote.content.ilike(needle)),
        )
        if not include_sensitive:
            stmt = stmt.where(PersonalNote.sensitivity != "sensitive")
        for row in (await db.scalars(stmt.limit(20))).all():
            results.append(
                {
                    "domain": "personal",
                    "type": "note",
                    "id": str(row.id),
                    "title": row.title,
                    "snippet": _snippet(row.content),
                    "route": "/personal",
                    "untrusted": True,
                }
            )
        events = select(LifeEvent).where(
            LifeEvent.user_id == user_id,
            LifeEvent.status != "deleted",
            or_(LifeEvent.title.ilike(needle), LifeEvent.description.ilike(needle)),
        )
        for row in (await db.scalars(events.limit(20))).all():
            results.append(
                {
                    "domain": "personal",
                    "type": "event",
                    "id": str(row.id),
                    "title": row.title,
                    "snippet": _snippet(row.description),
                    "route": "/personal",
                }
            )

    if wanted("productivity"):
        stmt = (
            select(Task)
            .where(
                Task.user_id == user_id,
                Task.status != "deleted",
                or_(Task.title.ilike(needle), Task.description.ilike(needle)),
            )
            .limit(30)
        )
        for row in (await db.scalars(stmt)).all():
            results.append(
                {
                    "domain": "productivity",
                    "type": "task",
                    "id": str(row.id),
                    "title": row.title,
                    "snippet": _snippet(row.description),
                    "route": "/productivity",
                    "status": row.status,
                }
            )

    if wanted("projects"):
        stmt = (
            select(Project)
            .where(
                Project.user_id == user_id,
                Project.status != "deleted",
                or_(
                    Project.name.ilike(needle),
                    Project.description.ilike(needle),
                    Project.repository_name.ilike(needle),
                ),
            )
            .limit(30)
        )
        for row in (await db.scalars(stmt)).all():
            results.append(
                {
                    "domain": "projects",
                    "type": "project",
                    "id": str(row.id),
                    "title": row.name,
                    "snippet": _snippet(row.description),
                    "route": "/projects",
                }
            )

    if wanted("academics"):
        stmt = (
            select(Course)
            .where(
                Course.user_id == user_id,
                Course.status != "deleted",
                or_(
                    Course.name.ilike(needle),
                    Course.code.ilike(needle),
                    Course.instructor.ilike(needle),
                ),
            )
            .limit(30)
        )
        for row in (await db.scalars(stmt)).all():
            results.append(
                {
                    "domain": "academics",
                    "type": "course",
                    "id": str(row.id),
                    "title": row.name,
                    "snippet": _snippet(row.instructor),
                    "route": "/academics",
                }
            )
        notes = (
            select(AcademicNote)
            .where(
                AcademicNote.user_id == user_id,
                AcademicNote.status != "deleted",
                or_(AcademicNote.title.ilike(needle), AcademicNote.content.ilike(needle)),
            )
            .limit(20)
        )
        for row in (await db.scalars(notes)).all():
            results.append(
                {
                    "domain": "academics",
                    "type": "note",
                    "id": str(row.id),
                    "title": row.title,
                    "snippet": _snippet(row.content),
                    "route": "/academics",
                }
            )

    if wanted("skills"):
        stmt = (
            select(Skill)
            .where(
                Skill.user_id == user_id,
                Skill.status != "deleted",
                or_(Skill.name.ilike(needle), Skill.description.ilike(needle)),
            )
            .limit(30)
        )
        for row in (await db.scalars(stmt)).all():
            results.append(
                {
                    "domain": "skills",
                    "type": "skill",
                    "id": str(row.id),
                    "title": row.name,
                    "snippet": _snippet(row.description),
                    "route": "/skills-learning",
                }
            )

    if wanted("relationships"):
        stmt = (
            select(RelationshipContact)
            .where(
                RelationshipContact.user_id == user_id,
                RelationshipContact.status != "deleted",
                RelationshipContact.name.ilike(needle),
            )
            .limit(30)
        )
        for row in (await db.scalars(stmt)).all():
            results.append(
                {
                    "domain": "relationships",
                    "type": "contact",
                    "id": str(row.id),
                    "title": row.name,
                    "snippet": _snippet(row.relationship_type),
                    "route": "/relationships",
                }
            )

    if wanted("goals"):
        stmt = (
            select(Goal)
            .where(
                Goal.user_id == user_id,
                Goal.status != "deleted",
                or_(Goal.title.ilike(needle), Goal.description.ilike(needle)),
            )
            .limit(30)
        )
        for row in (await db.scalars(stmt)).all():
            results.append(
                {
                    "domain": "goals",
                    "type": "goal",
                    "id": str(row.id),
                    "title": row.title,
                    "snippet": _snippet(row.description),
                    "route": "/goals",
                }
            )

    if wanted("knowledge"):
        stmt = (
            select(KnowledgeDocument)
            .where(
                KnowledgeDocument.user_id == user_id,
                KnowledgeDocument.status != "deleted",
                or_(
                    KnowledgeDocument.title.ilike(needle),
                    KnowledgeDocument.content.ilike(needle),
                    KnowledgeDocument.summary.ilike(needle),
                ),
            )
            .limit(30)
        )
        for row in (await db.scalars(stmt)).all():
            results.append(
                {
                    "domain": "knowledge",
                    "type": "document",
                    "id": str(row.id),
                    "title": row.title,
                    "snippet": _snippet(row.summary or row.content),
                    "route": "/knowledge",
                }
            )

    if wanted("memory"):
        from app.modules.memory.models import MemoryItem

        stmt = select(MemoryItem).where(
            MemoryItem.user_id == user_id,
            MemoryItem.status == "active",
            or_(MemoryItem.content_redacted.ilike(needle), MemoryItem.category.ilike(needle)),
        )
        if not include_sensitive:
            stmt = stmt.where(MemoryItem.sensitivity != "sensitive")
        for row in (await db.scalars(stmt.limit(30))).all():
            results.append(
                {
                    "domain": "memory",
                    "type": row.kind,
                    "id": str(row.id),
                    "title": row.category,
                    "snippet": _snippet(row.content_redacted),
                    "route": f"/memory/{row.id}",
                    "verification_status": row.verification_status,
                    "untrusted": True,
                }
            )

    # Deterministic ordering + pagination.
    results.sort(key=lambda item: item["title"].lower())
    sliced = results[max(0, offset) : max(0, offset) + max(1, min(limit, 100))]
    return {"query": query, "count": len(sliced), "total_matches": len(results), "results": sliced}
