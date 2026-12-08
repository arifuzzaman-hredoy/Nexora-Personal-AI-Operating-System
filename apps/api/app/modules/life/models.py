# mypy: ignore-errors
"""Phase 4 life-management domain models.

15 domains, separate normalized per-domain tables (schema ``life``), shared
conventions from :mod:`app.modules.life.base`. Sensitive payloads are flagged
and, for health/personal sensitive data, encrypted at rest where implemented.
No raw passwords, API tokens, or authentication secrets are stored in ordinary
records anywhere in this schema.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import utcnow
from app.modules.life.base import LifeEntity

S = "life"

# ===========================================================================
# 1. Personal management
# ===========================================================================


class PersonalProfile(LifeEntity):
    __tablename__ = "personal_profiles"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_personal_profiles_user"),
        {"schema": S},
    )

    full_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    preferred_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    bio: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    occupation: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    languages: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    website: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    sensitivity: Mapped[str] = mapped_column(String(16), nullable=False, default="private")


class PersonalInformation(LifeEntity):
    __tablename__ = "personal_information"
    __table_args__ = ({"schema": S},)

    key: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    value_enc: Mapped[bytes | None] = mapped_column(nullable=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general")
    sensitivity: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    source: Mapped[str] = mapped_column(String(120), nullable=False, default="user")


class PersonalPreference(LifeEntity):
    __tablename__ = "personal_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", "key", name="uq_personal_preferences_user_key"),
        {"schema": S},
    )

    key: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general")


class ImportantDate(LifeEntity):
    __tablename__ = "important_dates"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    recurrence: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="personal")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    remind_days_before: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )


class DailyActivity(LifeEntity):
    __tablename__ = "daily_activities"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general")
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    mood: Mapped[str] = mapped_column(String(32), nullable=False, default="")


class PersonalRecord(LifeEntity):
    __tablename__ = "personal_records"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    record_type: Mapped[str] = mapped_column(String(64), nullable=False, default="note")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False, default="user")
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    sensitivity: Mapped[str] = mapped_column(String(16), nullable=False, default="private")


class PersonalNote(LifeEntity):
    __tablename__ = "personal_notes"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    sensitivity: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    folder: Mapped[str] = mapped_column(String(120), nullable=False, default="")


class LifeEvent(LifeEntity):
    __tablename__ = "life_events"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    event_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="personal")
    importance: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")


# ===========================================================================
# 2. Productivity + Projects (shared project registry)
# ===========================================================================


class Project(LifeEntity):
    __tablename__ = "projects"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    repository_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    repository_owner: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    repository_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    branch: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    homepage: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    docs_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    deployment_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    color: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    assignments: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )


class Task(LifeEntity):
    __tablename__ = "tasks"
    __table_args__ = ({"schema": S},)

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.tasks.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recurrence: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    recurrence_rule: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    recurrence_next: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    estimated_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    actual_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    assigned_to: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="user")


class TaskDependency(LifeEntity):
    __tablename__ = "task_dependencies"
    __table_args__ = (
        UniqueConstraint("task_id", "depends_on_task_id", name="uq_task_dependencies_pair"),
        {"schema": S},
    )

    task_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    depends_on_task_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.tasks.id", ondelete="CASCADE"), nullable=False
    )


class Reminder(LifeEntity):
    __tablename__ = "reminders"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    remind_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    repeat: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    related_task_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.tasks.id", ondelete="CASCADE"), nullable=True
    )
    related_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.relationship_contacts.id", ondelete="CASCADE"),
        nullable=True,
    )
    related_event_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="in_app")


class Habit(LifeEntity):
    __tablename__ = "habits"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    frequency: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")
    target_per_period: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general")
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    best_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class HabitLog(LifeEntity):
    __tablename__ = "habit_logs"
    __table_args__ = (
        UniqueConstraint("habit_id", "log_date", name="uq_habit_logs_habit_day"),
        {"schema": S},
    )

    habit_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.habits.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    log_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    value: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Plan(LifeEntity):
    __tablename__ = "plans"
    __table_args__ = ({"schema": S},)

    plan_type: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    plan_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    week_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    goals: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    content: Mapped[dict[str, Any] | list[Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    generated_by: Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )


# ===========================================================================
# 3. Academic & study management
# ===========================================================================


class Institution(LifeEntity):
    __tablename__ = "institutions"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False, default="school")
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    website: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    enrolled_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    enrolled_to: Mapped[date | None] = mapped_column(Date, nullable=True)


class Department(LifeEntity):
    __tablename__ = "departments"
    __table_args__ = ({"schema": S},)

    institution_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.institutions.id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="")


class Course(LifeEntity):
    __tablename__ = "courses"
    __table_args__ = ({"schema": S},)

    institution_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.institutions.id", ondelete="SET NULL"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.departments.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    credits: Mapped[float] = mapped_column(
        Numeric(6, 2), nullable=False, default=0, server_default="0"
    )
    instructor: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    term: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Subject(LifeEntity):
    __tablename__ = "subjects"
    __table_args__ = ({"schema": S},)

    course_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.courses.id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="")


class Chapter(LifeEntity):
    __tablename__ = "chapters"
    __table_args__ = ({"schema": S},)

    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.subjects.id", ondelete="CASCADE"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class Topic(LifeEntity):
    __tablename__ = "topics"
    __table_args__ = ({"schema": S},)

    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.chapters.id", ondelete="CASCADE"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    confidence: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    last_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class Syllabus(LifeEntity):
    __tablename__ = "syllabus"
    __table_args__ = ({"schema": S},)

    course_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.courses.id", ondelete="CASCADE"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    source: Mapped[str] = mapped_column(String(120), nullable=False, default="user")


class ClassSchedule(LifeEntity):
    __tablename__ = "class_schedules"
    __table_args__ = ({"schema": S},)

    course_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.courses.id", ondelete="CASCADE"), nullable=True
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.subjects.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    day_of_week: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default="0"
    )
    start_time: Mapped[time] = mapped_column(Time, nullable=False, default=time(9, 0))
    end_time: Mapped[time] = mapped_column(Time, nullable=False, default=time(10, 0))
    room: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    instructor: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    recurrence: Mapped[str] = mapped_column(String(16), nullable=False, default="weekly")


class Exam(LifeEntity):
    __tablename__ = "exams"
    __table_args__ = ({"schema": S},)

    course_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.courses.id", ondelete="CASCADE"), nullable=True
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.subjects.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    exam_type: Mapped[str] = mapped_column(String(32), nullable=False, default="exam")
    exam_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    weight: Mapped[float] = mapped_column(
        Numeric(6, 2), nullable=False, default=0, server_default="0"
    )
    syllabus: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Assignment(LifeEntity):
    __tablename__ = "assignments"
    __table_args__ = ({"schema": S},)

    course_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.courses.id", ondelete="SET NULL"), nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.projects.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    submission_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    grade: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    feedback: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="user")


class Result(LifeEntity):
    __tablename__ = "results"
    __table_args__ = ({"schema": S},)

    course_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.courses.id", ondelete="SET NULL"), nullable=True
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.subjects.id", ondelete="SET NULL"), nullable=True
    )
    exam_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.exams.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    result_type: Mapped[str] = mapped_column(String(32), nullable=False, default="exam")
    score: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    max_score: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    grade: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class StudyPlan(LifeEntity):
    __tablename__ = "study_plans"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    goals: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    content: Mapped[dict[str, Any] | list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    generated_by: Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )


class RevisionSchedule(LifeEntity):
    __tablename__ = "revision_schedules"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.subjects.id", ondelete="SET NULL"), nullable=True
    )
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.chapters.id", ondelete="SET NULL"), nullable=True
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.topics.id", ondelete="SET NULL"), nullable=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default="30"
    )
    repeat: Mapped[str] = mapped_column(String(16), nullable=False, default="none")


class StudySession(LifeEntity):
    __tablename__ = "study_sessions"
    __table_args__ = ({"schema": S},)

    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.subjects.id", ondelete="SET NULL"), nullable=True
    )
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.chapters.id", ondelete="SET NULL"), nullable=True
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.topics.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    effectiveness: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="user")


class AcademicNote(LifeEntity):
    __tablename__ = "academic_notes"
    __table_args__ = ({"schema": S},)

    course_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.courses.id", ondelete="SET NULL"), nullable=True
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.subjects.id", ondelete="SET NULL"), nullable=True
    )
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.chapters.id", ondelete="SET NULL"), nullable=True
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.topics.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )


class LearningProgress(LifeEntity):
    __tablename__ = "learning_progress"
    __table_args__ = ({"schema": S},)

    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.topics.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="studied")
    score: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class AcademicGoal(LifeEntity):
    __tablename__ = "academic_goals"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    metric: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    target_value: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    current_value: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )


# ===========================================================================
# 4. Skills & learning
# ===========================================================================


class SkillCategory(LifeEntity):
    __tablename__ = "skill_categories"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Skill(LifeEntity):
    __tablename__ = "skills"
    __table_args__ = ({"schema": S},)

    category_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.skill_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    proficiency: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    target_proficiency: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default="5"
    )
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_practiced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class LearningRoadmap(LifeEntity):
    __tablename__ = "learning_roadmaps"
    __table_args__ = ({"schema": S},)

    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.skills.id", ondelete="CASCADE"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    milestones: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    generated_by: Mapped[str] = mapped_column(String(16), nullable=False, default="user")


class LearningResource(LifeEntity):
    __tablename__ = "learning_resources"
    __table_args__ = ({"schema": S},)

    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.skills.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False, default="tutorial")
    provider: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Certification(LifeEntity):
    __tablename__ = "certifications"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    issuer: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.skills.id", ondelete="SET NULL"), nullable=True
    )
    issued_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    credential_id: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")


class PracticalProject(LifeEntity):
    __tablename__ = "practical_projects"
    __table_args__ = ({"schema": S},)

    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.skills.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    repo_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    outcome: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    hours_spent: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, server_default="0"
    )
    completed_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class LearningSession(LifeEntity):
    __tablename__ = "learning_sessions"
    __table_args__ = ({"schema": S},)

    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.skills.id", ondelete="SET NULL"), nullable=True
    )
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.learning_resources.id", ondelete="SET NULL"),
        nullable=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    progress_delta: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )


class SkillAssessment(LifeEntity):
    __tablename__ = "skill_assessments"
    __table_args__ = ({"schema": S},)

    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.skills.id", ondelete="CASCADE"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    score: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    max_score: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    assessed_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)


class LearningGoal(LifeEntity):
    __tablename__ = "learning_goals"
    __table_args__ = ({"schema": S},)

    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.skills.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    target_value: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    current_value: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)


# ===========================================================================
# 5. Career & job management
# ===========================================================================


class CareerProfile(LifeEntity):
    __tablename__ = "career_profiles"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_career_profiles_user"),
        {"schema": S},
    )

    headline: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    current_role: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    current_company: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    industry: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    years_experience: Mapped[float] = mapped_column(
        Numeric(6, 1), nullable=False, default=0, server_default="0"
    )
    website: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    linkedin_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    github_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    career_goals: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )


class ResumeVersion(LifeEntity):
    __tablename__ = "resume_versions"
    __table_args__ = (
        UniqueConstraint("user_id", "version", name="uq_resume_versions_user_version"),
        {"schema": S},
    )

    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    target_role: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    file_ref: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="user")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Company(LifeEntity):
    __tablename__ = "companies"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    website: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    industry: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    size: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    relationship_status: Mapped[str] = mapped_column(String(32), nullable=False, default="prospect")


class JobDescription(LifeEntity):
    __tablename__ = "job_descriptions"
    __table_args__ = ({"schema": S},)

    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.companies.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    requirements: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    nice_to_have: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    responsibilities: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    source_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class JobApplication(LifeEntity):
    __tablename__ = "job_applications"
    __table_args__ = ({"schema": S},)

    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.companies.id", ondelete="SET NULL"), nullable=True
    )
    job_description_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.job_descriptions.id", ondelete="SET NULL"),
        nullable=True,
    )
    resume_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.resume_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    job_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    remote_policy: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    salary_range: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="user")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    # status: saved|applied|screening|interview|offer|rejected|withdrawn


class SkillRequirement(LifeEntity):
    __tablename__ = "skill_requirements"
    __table_args__ = ({"schema": S},)

    job_description_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.job_descriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_name: Mapped[str] = mapped_column(String(120), nullable=False)
    required_level: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    is_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Interview(LifeEntity):
    __tablename__ = "interviews"
    __table_args__ = ({"schema": S},)

    job_application_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.job_applications.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    interview_type: Mapped[str] = mapped_column(String(32), nullable=False, default="screening")
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default="30"
    )
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    meeting_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    feedback: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    rating: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class InterviewPreparation(LifeEntity):
    __tablename__ = "interview_preparation"
    __table_args__ = ({"schema": S},)

    interview_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.interviews.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    job_application_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.job_applications.id", ondelete="CASCADE"),
        nullable=True,
    )
    questions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    answers: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    checklist: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class CareerGoal(LifeEntity):
    __tablename__ = "career_goals"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class PortfolioItem(LifeEntity):
    __tablename__ = "portfolio_items"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    repo_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    image_ref: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.projects.id", ondelete="SET NULL"), nullable=True
    )
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    featured: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )


class ProfessionalNetworkingRecord(LifeEntity):
    __tablename__ = "professional_networking_records"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    company: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    relationship: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    last_contacted: Mapped[date | None] = mapped_column(Date, nullable=True)
    next_followup: Mapped[date | None] = mapped_column(Date, nullable=True)
    how_met: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )


# ===========================================================================
# 6. Project & assignment extras
# ===========================================================================


class ProjectMilestone(LifeEntity):
    __tablename__ = "project_milestones"
    __table_args__ = ({"schema": S},)

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProjectIssue(LifeEntity):
    __tablename__ = "project_issues"
    __table_args__ = ({"schema": S},)

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    labels: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    assignee: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    issue_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProjectBranch(LifeEntity):
    __tablename__ = "project_branches"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_project_branches_project_name"),
        {"schema": S},
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_protected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    last_commit_sha: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    last_commit_message: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    last_committed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ProjectRelease(LifeEntity):
    __tablename__ = "project_releases"
    __table_args__ = ({"schema": S},)

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tag: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")


class ProjectDocumentation(LifeEntity):
    __tablename__ = "project_documentation"
    __table_args__ = ({"schema": S},)

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False, default="note")
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="1")
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")


class Deployment(LifeEntity):
    __tablename__ = "deployments"
    __table_args__ = ({"schema": S},)

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    environment: Mapped[str] = mapped_column(String(32), nullable=False, default="production")
    version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deployed_by: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


# ===========================================================================
# 7. Health & fitness (highly sensitive; explicit consent required)
# ===========================================================================


class HealthConsent(LifeEntity):
    __tablename__ = "health_consent"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_health_consent_user"),
        {"schema": S},
    )

    consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scope: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FitnessGoal(LifeEntity):
    __tablename__ = "fitness_goals"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    metric: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    target_value: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    current_value: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class ExerciseRecord(LifeEntity):
    __tablename__ = "exercise_records"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    exercise_type: Mapped[str] = mapped_column(String(32), nullable=False, default="workout")
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    calories: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    distance: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    intensity: Mapped[str] = mapped_column(String(16), nullable=False, default="moderate")
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class WorkoutSchedule(LifeEntity):
    __tablename__ = "workout_schedules"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    day_of_week: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default="0"
    )
    scheduled_at: Mapped[time] = mapped_column(Time, nullable=False, default=time(7, 0))
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, server_default="30"
    )
    exercise_type: Mapped[str] = mapped_column(String(32), nullable=False, default="workout")
    plan: Mapped[dict[str, Any] | list[Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )


class ActivityTracking(LifeEntity):
    __tablename__ = "activity_tracking"
    __table_args__ = ({"schema": S},)

    activity_type: Mapped[str] = mapped_column(String(32), nullable=False, default="walk")
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    steps: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    distance: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    calories: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="manual")


class SleepRecord(LifeEntity):
    __tablename__ = "sleep_records"
    __table_args__ = ({"schema": S},)

    sleep_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sleep_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    quality: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class NutritionRecord(LifeEntity):
    __tablename__ = "nutrition_records"
    __table_args__ = ({"schema": S},)

    meal: Mapped[str] = mapped_column(String(32), nullable=False, default="meal")
    foods: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    calories: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    protein_g: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    carbs_g: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    fat_g: Mapped[float] = mapped_column(
        Numeric(12, 3), nullable=False, default=0, server_default="0"
    )
    consumed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class WaterTracking(LifeEntity):
    __tablename__ = "water_tracking"
    __table_args__ = ({"schema": S},)

    amount_ml: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    consumed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class WellnessJournal(LifeEntity):
    __tablename__ = "wellness_journals"
    __table_args__ = ({"schema": S},)

    entry_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    mood: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    energy: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    stress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    notes_enc: Mapped[bytes | None] = mapped_column(nullable=True)


# ===========================================================================
# 8. Relationship management (third-party PII protected; no private comms)
# ===========================================================================


class RelationshipContact(LifeEntity):
    __tablename__ = "relationship_contacts"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False, default="personal")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    favorite: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    sensitivity: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    how_met: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class RelationshipDate(LifeEntity):
    __tablename__ = "relationship_dates"
    __table_args__ = ({"schema": S},)

    contact_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.relationship_contacts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    recurrence: Mapped[str] = mapped_column(String(16), nullable=False, default="yearly")
    reminder_days_before: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class RelationshipNote(LifeEntity):
    __tablename__ = "relationship_notes"
    __table_args__ = ({"schema": S},)

    contact_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.relationship_contacts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    sensitivity: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class CommunicationReminder(LifeEntity):
    __tablename__ = "communication_reminders"
    __table_args__ = ({"schema": S},)

    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.relationship_contacts.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    remind_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    repeat: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class RelationshipEvent(LifeEntity):
    __tablename__ = "relationship_events"
    __table_args__ = ({"schema": S},)

    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.relationship_contacts.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    event_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, default="personal")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")


class PersonalCommitment(LifeEntity):
    __tablename__ = "personal_commitments"
    __table_args__ = ({"schema": S},)

    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.relationship_contacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")


# ===========================================================================
# 9. Finance (manual records; no payments or external integrations)
# ===========================================================================


class FinanceCategory(LifeEntity):
    __tablename__ = "finance_categories"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="expense")
    color: Mapped[str] = mapped_column(String(32), nullable=False, default="")


class FinanceIncome(LifeEntity):
    __tablename__ = "finance_income"
    __table_args__ = ({"schema": S},)

    source: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    income_type: Mapped[str] = mapped_column(String(32), nullable=False, default="salary")
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today, index=True)
    recurring: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class FinanceExpense(LifeEntity):
    __tablename__ = "finance_expenses"
    __table_args__ = ({"schema": S},)

    merchant: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.finance_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today, index=True)
    payment_method: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )


class Budget(LifeEntity):
    __tablename__ = "budgets"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    period: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    start_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.finance_categories.id", ondelete="SET NULL"),
        nullable=True,
    )


class SavingsGoal(LifeEntity):
    __tablename__ = "savings_goals"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    current_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class RecurringExpense(LifeEntity):
    __tablename__ = "recurring_expenses"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.finance_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    frequency: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    next_due: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


# ===========================================================================
# 10. Extracurricular
# ===========================================================================


class Club(LifeEntity):
    __tablename__ = "clubs"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    club_type: Mapped[str] = mapped_column(String(64), nullable=False, default="club")
    role: Mapped[str] = mapped_column(String(120), nullable=False, default="member")
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    meeting_frequency: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Organization(LifeEntity):
    __tablename__ = "organizations"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    organization_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="organization"
    )
    role: Mapped[str] = mapped_column(String(120), nullable=False, default="member")
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class ExtracurricularEvent(LifeEntity):
    __tablename__ = "extracurricular_events"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    event_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    club_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.clubs.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, default="event")
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    hours: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, server_default="0"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Competition(LifeEntity):
    __tablename__ = "competitions"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    competition_type: Mapped[str] = mapped_column(String(32), nullable=False, default="competition")
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    organization: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    result: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    rank: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Debate(LifeEntity):
    __tablename__ = "debates"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    motion: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    role: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    team: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    result: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Volunteering(LifeEntity):
    __tablename__ = "volunteering"
    __table_args__ = ({"schema": S},)

    organization: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    hours: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, server_default="0"
    )
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Achievement(LifeEntity):
    __tablename__ = "achievements"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    achieved_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general")
    evidence_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")


class Activity(LifeEntity):
    __tablename__ = "activities"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general")
    hours: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, server_default="0"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class ParticipationHistory(LifeEntity):
    __tablename__ = "participation_history"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    organization: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    hours: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, server_default="0"
    )
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


# ===========================================================================
# 11. Goals & future planning
# ===========================================================================


class Goal(LifeEntity):
    __tablename__ = "goals"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    domain: Mapped[str] = mapped_column(String(60), nullable=False, default="personal")
    goal_type: Mapped[str] = mapped_column(String(32), nullable=False, default="short_term")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="personal")


class GoalMilestone(LifeEntity):
    __tablename__ = "goal_milestones"
    __table_args__ = ({"schema": S},)

    goal_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.goals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    weight: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")


class GoalDependency(LifeEntity):
    __tablename__ = "goal_dependencies"
    __table_args__ = (
        UniqueConstraint("goal_id", "depends_on_goal_id", name="uq_goal_dependencies_pair"),
        {"schema": S},
    )

    goal_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.goals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    depends_on_goal_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.goals.id", ondelete="CASCADE"), nullable=False
    )


class StrategicPlan(LifeEntity):
    __tablename__ = "strategic_plans"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    horizon: Mapped[str] = mapped_column(String(32), nullable=False, default="yearly")
    content: Mapped[dict[str, Any] | list[Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    generated_by: Mapped[str] = mapped_column(String(16), nullable=False, default="user")


class GoalReview(LifeEntity):
    __tablename__ = "goal_reviews"
    __table_args__ = ({"schema": S},)

    goal_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.goals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    review_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    adjustments: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    next_actions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )


# ===========================================================================
# 12. Knowledge & document management
# ===========================================================================


class KnowledgeCategory(LifeEntity):
    __tablename__ = "knowledge_categories"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class KnowledgeDocument(LifeEntity):
    __tablename__ = "knowledge_documents"
    __table_args__ = ({"schema": S},)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.knowledge_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    source: Mapped[str] = mapped_column(String(120), nullable=False, default="user")
    source_ref: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="note")
    current_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    memory_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("memory.documents.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    retention: Mapped[str] = mapped_column(String(24), nullable=False, default="permanent")


class KnowledgeVersion(LifeEntity):
    __tablename__ = "knowledge_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "version", name="uq_knowledge_versions_doc_version"),
        {"schema": S},
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.knowledge_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    change_note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class KnowledgeLink(LifeEntity):
    __tablename__ = "knowledge_links"
    __table_args__ = ({"schema": S},)

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.knowledge_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_document_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(f"{S}.knowledge_documents.id", ondelete="CASCADE"),
        nullable=True,
    )
    memory_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    relation: Mapped[str] = mapped_column(String(32), nullable=False, default="related")
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")


# ===========================================================================
# 13. Digital life (no raw secrets, no authentication material)
# ===========================================================================


class Device(LifeEntity):
    __tablename__ = "devices"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    device_type: Mapped[str] = mapped_column(String(32), nullable=False, default="computer")
    os: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    manufacturer: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    model: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    purchased_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    warranty_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    location: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Application(LifeEntity):
    __tablename__ = "applications"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    vendor: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    platform: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    license_status: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    installed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class SoftwareInventoryItem(LifeEntity):
    __tablename__ = "software_inventory"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    vendor: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    platform: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    license_status: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    install_location_alias: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class AccountMetadata(LifeEntity):
    __tablename__ = "accounts_metadata"
    __table_args__ = ({"schema": S},)

    service_name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    account_type: Mapped[str] = mapped_column(String(32), nullable=False, default="personal")
    purpose: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    two_factor_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    last_reviewed: Mapped[date | None] = mapped_column(Date, nullable=True)


class CloudResource(LifeEntity):
    __tablename__ = "cloud_resources"
    __table_args__ = ({"schema": S},)

    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    region: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    cost_estimate: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, server_default="0"
    )
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )


class DomainRecord(LifeEntity):
    __tablename__ = "domains"
    __table_args__ = ({"schema": S},)

    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    registrar: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    registered_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    auto_renew: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    dns_provider: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    purpose: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class Website(LifeEntity):
    __tablename__ = "websites"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    purpose: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    platform: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    repository_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    domain_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.domains.id", ondelete="SET NULL"), nullable=True
    )


class Server(LifeEntity):
    __tablename__ = "servers"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    os: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    environment: Mapped[str] = mapped_column(String(32), nullable=False, default="production")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")


class DevelopmentEnvironment(LifeEntity):
    __tablename__ = "development_environments"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    environment_type: Mapped[str] = mapped_column(String(32), nullable=False, default="local")
    os: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    tools: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey(f"{S}.projects.id", ondelete="SET NULL"), nullable=True
    )
    path_alias: Mapped[str] = mapped_column(String(120), nullable=False, default="")


class Subscription(LifeEntity):
    __tablename__ = "subscriptions"
    __table_args__ = ({"schema": S},)

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    vendor: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, server_default="0"
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    billing_cycle: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    next_renewal: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    url: Mapped[str] = mapped_column(String(500), nullable=False, default="")


# Register __all__ for convenience (only mapped classes defined here).
import inspect as _inspect  # noqa: E402

__all__ = [
    _name
    for _name, _obj in list(globals().items())
    if _name[0].isupper() and _inspect.isclass(_obj) and getattr(_obj, "__module__", "") == __name__
]
