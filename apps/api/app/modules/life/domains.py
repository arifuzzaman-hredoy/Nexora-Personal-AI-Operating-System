# mypy: ignore-errors
"""Registration of all Phase 4 life-management domains on a shared router."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.life import models as m
from app.modules.life.factory import DomainSpec, FieldSpec, register_life_domain

F = FieldSpec

SENSITIVITY = F(type="str", default="private", max_length=16)
STATUS = F(type="str", default="active", max_length=32)


def _title(required: bool = True, name: str = "title") -> FieldSpec:
    return F(type="str", required=required, max_length=300)


def register_all(router: APIRouter) -> None:
    R = register_life_domain

    # ---------------- Personal ----------------
    R(
        router,
        DomainSpec(
            key="personal-preferences",
            prefix="/personal/preferences",
            model=m.PersonalPreference,
            domain="personal",
            title_field="key",
            search_fields=("key", "category"),
            memory_category="preferences",
            memory_kind="preference",
            fields={
                "key": F(type="str", required=True, max_length=120),
                "value": F(type="any"),
                "category": F(type="str", default="general", max_length=64),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="important-dates",
            prefix="/personal/dates",
            model=m.ImportantDate,
            domain="personal",
            search_fields=("title", "notes", "category"),
            fields={
                "title": _title(),
                "date": F(type="date", required=True),
                "recurrence": F(type="str", default="none", max_length=16),
                "category": F(type="str", default="personal", max_length=64),
                "notes": F(type="str", max_length=4000),
                "remind_days_before": F(type="int", default=1, ge=0, le=365),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="daily-activities",
            prefix="/personal/activities",
            model=m.DailyActivity,
            domain="personal",
            search_fields=("title", "description", "category"),
            fields={
                "title": _title(),
                "description": F(type="str", max_length=4000),
                "occurred_on": F(type="date"),
                "occurred_at": F(type="datetime"),
                "category": F(type="str", default="general", max_length=64),
                "duration_minutes": F(type="int", default=0, ge=0),
                "mood": F(type="str", max_length=32),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="personal-records",
            prefix="/personal/records",
            model=m.PersonalRecord,
            domain="personal",
            search_fields=("title", "content", "record_type", "source"),
            memory_category="personal",
            fields={
                "title": _title(),
                "record_type": F(type="str", default="note", max_length=64),
                "content": F(type="str", max_length=8000),
                "occurred_at": F(type="datetime"),
                "source": F(type="str", default="user", max_length=120),
                "tags": F(type="list_str"),
                "sensitivity": SENSITIVITY,
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="personal-notes",
            prefix="/personal/notes",
            model=m.PersonalNote,
            domain="personal",
            search_fields=("title", "content", "folder"),
            memory_category="personal",
            fields={
                "title": _title(),
                "content": F(type="str", max_length=20000),
                "tags": F(type="list_str"),
                "pinned": F(type="bool", default=False),
                "sensitivity": SENSITIVITY,
                "folder": F(type="str", max_length=120),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="life-events",
            prefix="/personal/events",
            model=m.LifeEvent,
            domain="personal",
            search_fields=("title", "description", "category"),
            memory_category="events",
            memory_kind="event",
            fields={
                "title": _title(),
                "description": F(type="str", max_length=8000),
                "event_date": F(type="datetime", required=True),
                "category": F(type="str", default="personal", max_length=64),
                "importance": F(type="str", default="normal", max_length=16),
            },
        ),
    )

    # ---------------- Productivity ----------------
    R(
        router,
        DomainSpec(
            key="tasks",
            prefix="/productivity/tasks",
            model=m.Task,
            domain="productivity",
            search_fields=("title", "description"),
            order_field="deadline",
            fields={
                "title": _title(),
                "description": F(type="str", max_length=8000),
                "project_id": F(type="uuid"),
                "parent_id": F(type="uuid"),
                "priority": F(type="str", default="medium", max_length=16),
                "deadline": F(type="datetime"),
                "start_at": F(type="datetime"),
                "recurrence": F(type="str", default="none", max_length=16),
                "recurrence_rule": F(type="str", max_length=200),
                "tags": F(type="list_str"),
                "estimated_minutes": F(type="int", default=0, ge=0),
                "actual_minutes": F(type="int", default=0, ge=0),
                "progress": F(type="int", default=0, ge=0, le=100),
                "assigned_to": F(type="str", max_length=120),
                "source": F(type="str", default="user", max_length=60),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="task-dependencies",
            prefix="/productivity/dependencies",
            model=m.TaskDependency,
            domain="productivity",
            title_field="task_id",
            search_fields=(),
            fields={
                "task_id": F(type="uuid", required=True),
                "depends_on_task_id": F(type="uuid", required=True),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="reminders",
            prefix="/productivity/reminders",
            model=m.Reminder,
            domain="productivity",
            search_fields=("title", "body"),
            order_field="remind_at",
            fields={
                "title": _title(),
                "body": F(type="str", max_length=4000),
                "remind_at": F(type="datetime", required=True),
                "repeat": F(type="str", default="none", max_length=16),
                "related_task_id": F(type="uuid"),
                "related_contact_id": F(type="uuid"),
                "related_event_id": F(type="uuid"),
                "channel": F(type="str", default="in_app", max_length=32),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="habits",
            prefix="/productivity/habits",
            model=m.Habit,
            domain="productivity",
            title_field="name",
            search_fields=("name", "description", "category"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "description": F(type="str", max_length=4000),
                "frequency": F(type="str", default="daily", max_length=16),
                "target_per_period": F(type="int", default=1, ge=1),
                "category": F(type="str", default="general", max_length=64),
                "active": F(type="bool", default=True),
                "start_date": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="habit-logs",
            prefix="/productivity/habit-logs",
            model=m.HabitLog,
            domain="productivity",
            title_field="habit_id",
            search_fields=("note",),
            fields={
                "habit_id": F(type="uuid", required=True),
                "log_date": F(type="date"),
                "completed": F(type="bool", default=False),
                "value": F(type="float", default=0, ge=0),
                "note": F(type="str", max_length=2000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="plans",
            prefix="/productivity/plans",
            model=m.Plan,
            domain="productivity",
            search_fields=("title",),
            fields={
                "plan_type": F(type="str", default="daily", max_length=16),
                "title": F(type="str", max_length=300),
                "plan_date": F(type="date"),
                "week_start": F(type="date"),
                "goals": F(type="list"),
                "content": F(type="any"),
                "generated_by": F(type="str", default="user", max_length=16),
                "approved": F(type="bool", default=False),
            },
        ),
    )

    # ---------------- Projects ----------------
    R(
        router,
        DomainSpec(
            key="projects",
            prefix="/projects",
            model=m.Project,
            domain="projects",
            title_field="name",
            search_fields=("name", "description", "repository_name"),
            order_field="updated_at",
            memory_category="projects",
            memory_kind="fact",
            fields={
                "name": F(type="str", required=True, max_length=300),
                "description": F(type="str", max_length=8000),
                "priority": F(type="str", default="medium", max_length=16),
                "start_date": F(type="date"),
                "target_date": F(type="date"),
                "repository_url": F(type="str", max_length=500),
                "repository_owner": F(type="str", max_length=120),
                "repository_name": F(type="str", max_length=120),
                "branch": F(type="str", max_length=120),
                "homepage": F(type="str", max_length=500),
                "docs_url": F(type="str", max_length=500),
                "deployment_url": F(type="str", max_length=500),
                "color": F(type="str", max_length=32),
                "progress": F(type="int", default=0, ge=0, le=100),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="project-milestones",
            prefix="/projects/milestones",
            model=m.ProjectMilestone,
            domain="projects",
            search_fields=("title", "description"),
            fields={
                "project_id": F(type="uuid", required=True),
                "title": _title(),
                "description": F(type="str", max_length=4000),
                "target_date": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="project-issues",
            prefix="/projects/issues",
            model=m.ProjectIssue,
            domain="projects",
            search_fields=("title", "body", "assignee"),
            fields={
                "project_id": F(type="uuid", required=True),
                "title": _title(),
                "body": F(type="str", max_length=8000),
                "labels": F(type="list_str"),
                "assignee": F(type="str", max_length=120),
                "issue_number": F(type="int", ge=1),
                "url": F(type="str", max_length=500),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="project-branches",
            prefix="/projects/branches",
            model=m.ProjectBranch,
            domain="projects",
            title_field="name",
            search_fields=("name", "last_commit_message"),
            fields={
                "project_id": F(type="uuid", required=True),
                "name": F(type="str", required=True, max_length=200),
                "is_default": F(type="bool", default=False),
                "is_protected": F(type="bool", default=False),
                "last_commit_sha": F(type="str", max_length=64),
                "last_commit_message": F(type="str", max_length=500),
                "last_committed_at": F(type="datetime"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="project-releases",
            prefix="/projects/releases",
            model=m.ProjectRelease,
            domain="projects",
            title_field="tag",
            search_fields=("tag", "name", "notes"),
            fields={
                "project_id": F(type="uuid", required=True),
                "tag": F(type="str", required=True, max_length=64),
                "name": F(type="str", max_length=300),
                "notes": F(type="str", max_length=8000),
                "released_at": F(type="datetime"),
                "url": F(type="str", max_length=500),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="project-documentation",
            prefix="/projects/documentation",
            model=m.ProjectDocumentation,
            domain="projects",
            search_fields=("title", "content"),
            fields={
                "project_id": F(type="uuid", required=True),
                "title": _title(),
                "content": F(type="str", max_length=20000),
                "doc_type": F(type="str", default="note", max_length=32),
                "version": F(type="str", default="1", max_length=32),
                "url": F(type="str", max_length=500),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="assignments",
            prefix="/projects/assignments",
            model=m.Assignment,
            domain="projects",
            search_fields=("title", "description"),
            order_field="deadline",
            memory_category="tasks",
            fields={
                "title": _title(),
                "description": F(type="str", max_length=8000),
                "course_id": F(type="uuid"),
                "project_id": F(type="uuid"),
                "assigned_at": F(type="datetime"),
                "deadline": F(type="datetime"),
                "priority": F(type="str", default="medium", max_length=16),
                "submission_url": F(type="str", max_length=500),
                "submitted_at": F(type="datetime"),
                "grade": F(type="str", max_length=32),
                "feedback": F(type="str", max_length=4000),
                "source": F(type="str", default="user", max_length=60),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="deployments",
            prefix="/projects/deployments",
            model=m.Deployment,
            domain="projects",
            search_fields=("environment", "version", "notes"),
            fields={
                "project_id": F(type="uuid", required=True),
                "environment": F(type="str", default="production", max_length=32),
                "version": F(type="str", max_length=64),
                "url": F(type="str", max_length=500),
                "deployed_at": F(type="datetime"),
                "deployed_by": F(type="str", max_length=120),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )

    # ---------------- Academics ----------------
    R(
        router,
        DomainSpec(
            key="institutions",
            prefix="/academics/institutions",
            model=m.Institution,
            domain="academics",
            search_fields=("name", "location"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "type": F(type="str", default="school", max_length=64),
                "location": F(type="str", max_length=200),
                "website": F(type="str", max_length=500),
                "enrolled_from": F(type="date"),
                "enrolled_to": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="departments",
            prefix="/academics/departments",
            model=m.Department,
            domain="academics",
            search_fields=("name", "code"),
            fields={
                "institution_id": F(type="uuid"),
                "name": F(type="str", required=True, max_length=300),
                "code": F(type="str", max_length=32),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="courses",
            prefix="/academics/courses",
            model=m.Course,
            domain="academics",
            search_fields=("name", "code", "instructor", "term"),
            memory_category="academic",
            fields={
                "institution_id": F(type="uuid"),
                "department_id": F(type="uuid"),
                "name": F(type="str", required=True, max_length=300),
                "code": F(type="str", max_length=32),
                "credits": F(type="float", default=0, ge=0),
                "instructor": F(type="str", max_length=200),
                "term": F(type="str", max_length=64),
                "start_date": F(type="date"),
                "end_date": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="subjects",
            prefix="/academics/subjects",
            model=m.Subject,
            domain="academics",
            search_fields=("name", "code"),
            fields={
                "course_id": F(type="uuid"),
                "name": F(type="str", required=True, max_length=300),
                "code": F(type="str", max_length=32),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="chapters",
            prefix="/academics/chapters",
            model=m.Chapter,
            domain="academics",
            search_fields=("title",),
            fields={
                "subject_id": F(type="uuid"),
                "title": _title(),
                "position": F(type="int", default=0, ge=0),
                "target_date": F(type="date"),
                "progress": F(type="int", default=0, ge=0, le=100),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="topics",
            prefix="/academics/topics",
            model=m.Topic,
            domain="academics",
            search_fields=("title",),
            fields={
                "chapter_id": F(type="uuid"),
                "title": _title(),
                "confidence": F(type="int", default=0, ge=0, le=5),
                "difficulty": F(type="str", default="medium", max_length=16),
                "last_reviewed_at": F(type="datetime"),
                "position": F(type="int", default=0, ge=0),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="syllabus",
            prefix="/academics/syllabus",
            model=m.Syllabus,
            domain="academics",
            search_fields=("title", "content"),
            fields={
                "course_id": F(type="uuid"),
                "title": _title(),
                "content": F(type="str", max_length=20000),
                "version": F(type="int", default=1, ge=1),
                "source": F(type="str", default="user", max_length=120),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="class-schedules",
            prefix="/academics/schedules",
            model=m.ClassSchedule,
            domain="academics",
            search_fields=("title", "room", "instructor"),
            fields={
                "course_id": F(type="uuid"),
                "subject_id": F(type="uuid"),
                "title": _title(),
                "day_of_week": F(type="int", default=0, ge=0, le=6),
                "start_time": F(type="time", required=True),
                "end_time": F(type="time", required=True),
                "room": F(type="str", max_length=120),
                "instructor": F(type="str", max_length=200),
                "start_date": F(type="date"),
                "end_date": F(type="date"),
                "recurrence": F(type="str", default="weekly", max_length=16),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="exams",
            prefix="/academics/exams",
            model=m.Exam,
            domain="academics",
            search_fields=("title", "exam_type", "location"),
            order_field="exam_date",
            fields={
                "course_id": F(type="uuid"),
                "subject_id": F(type="uuid"),
                "title": _title(),
                "exam_type": F(type="str", default="exam", max_length=32),
                "exam_date": F(type="datetime", required=True),
                "location": F(type="str", max_length=200),
                "weight": F(type="float", default=0, ge=0),
                "syllabus": F(type="str", max_length=8000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="academic-assignments",
            prefix="/academics/assignments",
            model=m.Assignment,
            domain="academics",
            search_fields=("title", "description"),
            order_field="deadline",
            fields={
                "title": _title(),
                "description": F(type="str", max_length=8000),
                "course_id": F(type="uuid"),
                "assigned_at": F(type="datetime"),
                "deadline": F(type="datetime"),
                "priority": F(type="str", default="medium", max_length=16),
                "submission_url": F(type="str", max_length=500),
                "submitted_at": F(type="datetime"),
                "grade": F(type="str", max_length=32),
                "feedback": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="results",
            prefix="/academics/results",
            model=m.Result,
            domain="academics",
            search_fields=("title", "grade", "result_type"),
            fields={
                "course_id": F(type="uuid"),
                "subject_id": F(type="uuid"),
                "exam_id": F(type="uuid"),
                "title": _title(),
                "result_type": F(type="str", default="exam", max_length=32),
                "score": F(type="float", default=0, ge=0),
                "max_score": F(type="float", default=0, ge=0),
                "grade": F(type="str", max_length=32),
                "occurred_on": F(type="date"),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="study-plans",
            prefix="/academics/study-plans",
            model=m.StudyPlan,
            domain="academics",
            search_fields=("title",),
            fields={
                "title": _title(),
                "start_date": F(type="date", required=True),
                "end_date": F(type="date", required=True),
                "goals": F(type="list"),
                "content": F(type="any"),
                "generated_by": F(type="str", default="user", max_length=16),
                "approved": F(type="bool", default=False),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="revision-schedules",
            prefix="/academics/revision-schedules",
            model=m.RevisionSchedule,
            domain="academics",
            search_fields=("title",),
            order_field="scheduled_at",
            fields={
                "title": _title(),
                "subject_id": F(type="uuid"),
                "chapter_id": F(type="uuid"),
                "topic_id": F(type="uuid"),
                "scheduled_at": F(type="datetime", required=True),
                "duration_minutes": F(type="int", default=30, ge=1),
                "repeat": F(type="str", default="none", max_length=16),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="study-sessions",
            prefix="/academics/study-sessions",
            model=m.StudySession,
            domain="academics",
            title_field="subject_id",
            search_fields=("notes",),
            fields={
                "subject_id": F(type="uuid"),
                "chapter_id": F(type="uuid"),
                "topic_id": F(type="uuid"),
                "started_at": F(type="datetime"),
                "ended_at": F(type="datetime"),
                "duration_minutes": F(type="int", default=0, ge=0),
                "notes": F(type="str", max_length=4000),
                "effectiveness": F(type="int", default=0, ge=0, le=5),
                "source": F(type="str", default="user", max_length=60),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="academic-notes",
            prefix="/academics/notes",
            model=m.AcademicNote,
            domain="academics",
            search_fields=("title", "content"),
            memory_category="academic",
            memory_kind="note",
            fields={
                "course_id": F(type="uuid"),
                "subject_id": F(type="uuid"),
                "chapter_id": F(type="uuid"),
                "topic_id": F(type="uuid"),
                "title": _title(),
                "content": F(type="str", max_length=20000),
                "tags": F(type="list_str"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="learning-progress",
            prefix="/academics/progress",
            model=m.LearningProgress,
            domain="academics",
            title_field="kind",
            search_fields=("note", "kind"),
            fields={
                "topic_id": F(type="uuid"),
                "kind": F(type="str", default="studied", max_length=32),
                "score": F(type="float", ge=0),
                "note": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="academic-goals",
            prefix="/academics/goals",
            model=m.AcademicGoal,
            domain="academics",
            search_fields=("title", "description", "metric"),
            memory_category="academic",
            memory_kind="goal",
            fields={
                "title": _title(),
                "description": F(type="str", max_length=4000),
                "target_date": F(type="date"),
                "metric": F(type="str", max_length=120),
                "target_value": F(type="float", default=0, ge=0),
                "current_value": F(type="float", default=0, ge=0),
            },
        ),
    )

    # ---------------- Skills & learning ----------------
    R(
        router,
        DomainSpec(
            key="skill-categories",
            prefix="/skills/categories",
            model=m.SkillCategory,
            domain="skills",
            title_field="name",
            search_fields=("name", "description"),
            fields={
                "name": F(type="str", required=True, max_length=120),
                "description": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="skills",
            prefix="/skills",
            model=m.Skill,
            domain="skills",
            title_field="name",
            search_fields=("name", "description"),
            memory_category="skills",
            memory_kind="fact",
            fields={
                "category_id": F(type="uuid"),
                "name": F(type="str", required=True, max_length=300),
                "description": F(type="str", max_length=4000),
                "proficiency": F(type="int", default=0, ge=0, le=5),
                "target_proficiency": F(type="int", default=5, ge=0, le=5),
                "started_on": F(type="date"),
                "last_practiced_at": F(type="datetime"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="learning-roadmaps",
            prefix="/skills/roadmaps",
            model=m.LearningRoadmap,
            domain="skills",
            search_fields=("title",),
            fields={
                "skill_id": F(type="uuid"),
                "title": _title(),
                "milestones": F(type="list"),
                "start_date": F(type="date"),
                "target_date": F(type="date"),
                "progress": F(type="int", default=0, ge=0, le=100),
                "generated_by": F(type="str", default="user", max_length=16),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="learning-resources",
            prefix="/skills/resources",
            model=m.LearningResource,
            domain="skills",
            search_fields=("title", "provider", "resource_type"),
            fields={
                "skill_id": F(type="uuid"),
                "title": _title(),
                "resource_type": F(type="str", default="tutorial", max_length=32),
                "provider": F(type="str", max_length=120),
                "url": F(type="str", max_length=500),
                "progress": F(type="int", default=0, ge=0, le=100),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="certifications",
            prefix="/skills/certifications",
            model=m.Certification,
            domain="skills",
            search_fields=("name", "issuer"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "issuer": F(type="str", max_length=200),
                "skill_id": F(type="uuid"),
                "issued_on": F(type="date"),
                "expires_on": F(type="date"),
                "credential_id": F(type="str", max_length=120),
                "url": F(type="str", max_length=500),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="practical-projects",
            prefix="/skills/projects",
            model=m.PracticalProject,
            domain="skills",
            title_field="name",
            search_fields=("name", "description"),
            fields={
                "skill_id": F(type="uuid"),
                "name": F(type="str", required=True, max_length=300),
                "description": F(type="str", max_length=4000),
                "repo_url": F(type="str", max_length=500),
                "outcome": F(type="str", max_length=4000),
                "hours_spent": F(type="float", default=0, ge=0),
                "completed_on": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="learning-sessions",
            prefix="/skills/sessions",
            model=m.LearningSession,
            domain="skills",
            title_field="skill_id",
            search_fields=("notes",),
            fields={
                "skill_id": F(type="uuid"),
                "resource_id": F(type="uuid"),
                "started_at": F(type="datetime"),
                "ended_at": F(type="datetime"),
                "duration_minutes": F(type="int", default=0, ge=0),
                "notes": F(type="str", max_length=4000),
                "progress_delta": F(type="int", default=0),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="skill-assessments",
            prefix="/skills/assessments",
            model=m.SkillAssessment,
            domain="skills",
            search_fields=("title", "notes"),
            fields={
                "skill_id": F(type="uuid"),
                "title": _title(),
                "score": F(type="float", default=0, ge=0),
                "max_score": F(type="float", default=0, ge=0),
                "notes": F(type="str", max_length=4000),
                "assessed_on": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="learning-goals",
            prefix="/skills/goals",
            model=m.LearningGoal,
            domain="skills",
            search_fields=("title",),
            memory_category="skills",
            memory_kind="goal",
            fields={
                "skill_id": F(type="uuid"),
                "title": _title(),
                "target_value": F(type="float", default=0, ge=0),
                "current_value": F(type="float", default=0, ge=0),
                "target_date": F(type="date"),
            },
        ),
    )

    # ---------------- Career ----------------
    R(
        router,
        DomainSpec(
            key="resume-versions",
            prefix="/career/resumes",
            model=m.ResumeVersion,
            domain="career",
            search_fields=("title", "content", "target_role"),
            fields={
                "version": F(type="int", default=1, ge=1),
                "title": F(type="str", max_length=300),
                "content": F(type="str", max_length=40000),
                "target_role": F(type="str", max_length=200),
                "file_ref": F(type="str", max_length=500),
                "source": F(type="str", default="user", max_length=60),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="companies",
            prefix="/career/companies",
            model=m.Company,
            domain="career",
            title_field="name",
            search_fields=("name", "industry", "notes"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "website": F(type="str", max_length=500),
                "industry": F(type="str", max_length=120),
                "location": F(type="str", max_length=200),
                "size": F(type="str", max_length=32),
                "notes": F(type="str", max_length=4000),
                "relationship_status": F(type="str", default="prospect", max_length=32),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="job-descriptions",
            prefix="/career/job-descriptions",
            model=m.JobDescription,
            domain="career",
            search_fields=("title", "content"),
            fields={
                "company_id": F(type="uuid"),
                "title": _title(),
                "content": F(type="str", max_length=40000),
                "requirements": F(type="list_str"),
                "nice_to_have": F(type="list_str"),
                "responsibilities": F(type="list_str"),
                "source_url": F(type="str", max_length=500),
                "captured_at": F(type="datetime"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="skill-requirements",
            prefix="/career/skill-requirements",
            model=m.SkillRequirement,
            domain="career",
            title_field="skill_name",
            search_fields=("skill_name", "notes"),
            fields={
                "job_description_id": F(type="uuid", required=True),
                "skill_name": F(type="str", required=True, max_length=120),
                "required_level": F(type="str", max_length=32),
                "is_required": F(type="bool", default=True),
                "notes": F(type="str", max_length=2000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="job-applications",
            prefix="/career/applications",
            model=m.JobApplication,
            domain="career",
            search_fields=("title", "notes"),
            order_field="updated_at",
            memory_category="career",
            fields={
                "company_id": F(type="uuid"),
                "job_description_id": F(type="uuid"),
                "resume_version_id": F(type="uuid"),
                "title": _title(),
                "job_url": F(type="str", max_length=500),
                "location": F(type="str", max_length=200),
                "remote_policy": F(type="str", max_length=32),
                "salary_range": F(type="str", max_length=120),
                "applied_at": F(type="datetime"),
                "deadline": F(type="datetime"),
                "source": F(type="str", default="user", max_length=60),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="interviews",
            prefix="/career/interviews",
            model=m.Interview,
            domain="career",
            search_fields=("title", "notes", "interview_type"),
            order_field="scheduled_at",
            fields={
                "job_application_id": F(type="uuid"),
                "title": _title(),
                "interview_type": F(type="str", default="screening", max_length=32),
                "scheduled_at": F(type="datetime", required=True),
                "duration_minutes": F(type="int", default=30, ge=1),
                "location": F(type="str", max_length=200),
                "meeting_url": F(type="str", max_length=500),
                "notes": F(type="str", max_length=4000),
                "feedback": F(type="str", max_length=4000),
                "rating": F(type="int", default=0, ge=0, le=5),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="interview-preparation",
            prefix="/career/interview-preparation",
            model=m.InterviewPreparation,
            domain="career",
            title_field="interview_id",
            search_fields=("notes",),
            fields={
                "interview_id": F(type="uuid"),
                "job_application_id": F(type="uuid"),
                "questions": F(type="list_str"),
                "answers": F(type="list"),
                "checklist": F(type="list_str"),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="career-goals",
            prefix="/career/goals",
            model=m.CareerGoal,
            domain="career",
            search_fields=("title", "description"),
            memory_category="career",
            memory_kind="goal",
            fields={
                "title": _title(),
                "description": F(type="str", max_length=4000),
                "target_date": F(type="date"),
                "progress": F(type="int", default=0, ge=0, le=100),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="portfolio-items",
            prefix="/career/portfolio",
            model=m.PortfolioItem,
            domain="career",
            search_fields=("title", "description"),
            fields={
                "title": _title(),
                "description": F(type="str", max_length=4000),
                "url": F(type="str", max_length=500),
                "repo_url": F(type="str", max_length=500),
                "image_ref": F(type="str", max_length=500),
                "project_id": F(type="uuid"),
                "tags": F(type="list_str"),
                "featured": F(type="bool", default=False),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="professional-networking",
            prefix="/career/networking",
            model=m.ProfessionalNetworkingRecord,
            domain="career",
            title_field="name",
            search_fields=("name", "company", "role", "notes"),
            fields={
                "name": F(type="str", required=True, max_length=200),
                "company": F(type="str", max_length=200),
                "role": F(type="str", max_length=200),
                "relationship": F(type="str", max_length=120),
                "last_contacted": F(type="date"),
                "next_followup": F(type="date"),
                "how_met": F(type="str", max_length=2000),
                "notes": F(type="str", max_length=4000),
                "tags": F(type="list_str"),
            },
        ),
    )

    # ---------------- Health & fitness (sensitive; consent required) -------
    R(
        router,
        DomainSpec(
            key="fitness-goals",
            prefix="/health/fitness-goals",
            model=m.FitnessGoal,
            domain="health",
            search_fields=("title", "metric"),
            memory_category="health",
            memory_kind="goal",
            memory_sensitivity="sensitive",
            fields={
                "title": _title(),
                "metric": F(type="str", max_length=120),
                "target_value": F(type="float", default=0, ge=0),
                "current_value": F(type="float", default=0, ge=0),
                "unit": F(type="str", max_length=32),
                "target_date": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="exercise-records",
            prefix="/health/exercise",
            model=m.ExerciseRecord,
            domain="health",
            title_field="name",
            search_fields=("name", "exercise_type"),
            memory_category="health",
            memory_sensitivity="sensitive",
            fields={
                "name": F(type="str", required=True, max_length=300),
                "exercise_type": F(type="str", default="workout", max_length=32),
                "duration_minutes": F(type="int", default=0, ge=0),
                "calories": F(type="float", default=0, ge=0),
                "distance": F(type="float", default=0, ge=0),
                "intensity": F(type="str", default="moderate", max_length=16),
                "occurred_at": F(type="datetime"),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="workout-schedules",
            prefix="/health/schedules",
            model=m.WorkoutSchedule,
            domain="health",
            title_field="name",
            search_fields=("name", "exercise_type"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "day_of_week": F(type="int", default=0, ge=0, le=6),
                "scheduled_at": F(type="time", required=True),
                "duration_minutes": F(type="int", default=30, ge=1),
                "exercise_type": F(type="str", default="workout", max_length=32),
                "plan": F(type="any"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="activity-tracking",
            prefix="/health/activity",
            model=m.ActivityTracking,
            domain="health",
            title_field="activity_type",
            search_fields=("activity_type", "source"),
            fields={
                "activity_type": F(type="str", default="walk", max_length=32),
                "duration_minutes": F(type="int", default=0, ge=0),
                "steps": F(type="int", default=0, ge=0),
                "distance": F(type="float", default=0, ge=0),
                "calories": F(type="float", default=0, ge=0),
                "occurred_at": F(type="datetime"),
                "source": F(type="str", default="manual", max_length=60),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="sleep-records",
            prefix="/health/sleep",
            model=m.SleepRecord,
            domain="health",
            title_field="sleep_start",
            search_fields=("notes",),
            fields={
                "sleep_start": F(type="datetime", required=True),
                "sleep_end": F(type="datetime", required=True),
                "duration_minutes": F(type="int", default=0, ge=0),
                "quality": F(type="int", default=0, ge=0, le=5),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="nutrition-records",
            prefix="/health/nutrition",
            model=m.NutritionRecord,
            domain="health",
            title_field="meal",
            search_fields=("meal", "notes"),
            fields={
                "meal": F(type="str", default="meal", max_length=32),
                "foods": F(type="list"),
                "calories": F(type="float", default=0, ge=0),
                "protein_g": F(type="float", default=0, ge=0),
                "carbs_g": F(type="float", default=0, ge=0),
                "fat_g": F(type="float", default=0, ge=0),
                "consumed_at": F(type="datetime"),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="water-tracking",
            prefix="/health/water",
            model=m.WaterTracking,
            domain="health",
            title_field="amount_ml",
            search_fields=("notes",),
            fields={
                "amount_ml": F(type="int", default=0, ge=0),
                "consumed_at": F(type="datetime"),
                "notes": F(type="str", max_length=2000),
            },
        ),
    )

    # ---------------- Relationships ----------------
    R(
        router,
        DomainSpec(
            key="relationship-contacts",
            prefix="/relationships/contacts",
            model=m.RelationshipContact,
            domain="relationships",
            title_field="name",
            search_fields=("name", "relationship_type", "notes"),
            memory_category="relationships",
            memory_kind="fact",
            memory_sensitivity="private",
            fields={
                "name": F(type="str", required=True, max_length=200),
                "relationship_type": F(type="str", default="personal", max_length=64),
                "notes": F(type="str", max_length=4000),
                "tags": F(type="list_str"),
                "favorite": F(type="bool", default=False),
                "sensitivity": SENSITIVITY,
                "how_met": F(type="str", max_length=2000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="relationship-dates",
            prefix="/relationships/dates",
            model=m.RelationshipDate,
            domain="relationships",
            search_fields=("title", "notes"),
            fields={
                "contact_id": F(type="uuid", required=True),
                "title": _title(),
                "date": F(type="date", required=True),
                "recurrence": F(type="str", default="yearly", max_length=16),
                "reminder_days_before": F(type="int", default=3, ge=0, le=365),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="relationship-notes",
            prefix="/relationships/notes",
            model=m.RelationshipNote,
            domain="relationships",
            search_fields=("title", "content"),
            fields={
                "contact_id": F(type="uuid", required=True),
                "title": _title(),
                "content": F(type="str", max_length=8000),
                "sensitivity": SENSITIVITY,
                "occurred_at": F(type="datetime"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="communication-reminders",
            prefix="/relationships/reminders",
            model=m.CommunicationReminder,
            domain="relationships",
            search_fields=("title", "notes"),
            order_field="remind_at",
            fields={
                "contact_id": F(type="uuid"),
                "title": _title(),
                "remind_at": F(type="datetime", required=True),
                "repeat": F(type="str", default="none", max_length=16),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="relationship-events",
            prefix="/relationships/events",
            model=m.RelationshipEvent,
            domain="relationships",
            search_fields=("title", "notes", "event_type"),
            order_field="event_date",
            fields={
                "contact_id": F(type="uuid"),
                "title": _title(),
                "event_date": F(type="datetime", required=True),
                "event_type": F(type="str", default="personal", max_length=32),
                "notes": F(type="str", max_length=4000),
                "location": F(type="str", max_length=200),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="personal-commitments",
            prefix="/relationships/commitments",
            model=m.PersonalCommitment,
            domain="relationships",
            search_fields=("title", "description"),
            order_field="due_at",
            fields={
                "contact_id": F(type="uuid"),
                "title": _title(),
                "description": F(type="str", max_length=4000),
                "due_at": F(type="datetime"),
                "priority": F(type="str", default="medium", max_length=16),
            },
        ),
    )

    # ---------------- Finance ----------------
    R(
        router,
        DomainSpec(
            key="finance-categories",
            prefix="/finance/categories",
            model=m.FinanceCategory,
            domain="finance",
            title_field="name",
            search_fields=("name",),
            fields={
                "name": F(type="str", required=True, max_length=120),
                "kind": F(type="str", default="expense", max_length=16),
                "color": F(type="str", max_length=32),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="finance-income",
            prefix="/finance/income",
            model=m.FinanceIncome,
            domain="finance",
            title_field="source",
            search_fields=("source", "notes"),
            order_field="occurred_on",
            memory_category="finance",
            memory_sensitivity="sensitive",
            fields={
                "source": F(type="str", required=True, max_length=200),
                "amount": F(type="float", default=0, ge=0),
                "currency": F(type="str", default="USD", max_length=3),
                "income_type": F(type="str", default="salary", max_length=32),
                "occurred_on": F(type="date"),
                "recurring": F(type="bool", default=False),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="finance-expenses",
            prefix="/finance/expenses",
            model=m.FinanceExpense,
            domain="finance",
            title_field="merchant",
            search_fields=("merchant", "notes"),
            order_field="occurred_on",
            memory_category="finance",
            memory_sensitivity="sensitive",
            fields={
                "merchant": F(type="str", max_length=200),
                "category_id": F(type="uuid"),
                "amount": F(type="float", default=0, ge=0),
                "currency": F(type="str", default="USD", max_length=3),
                "occurred_on": F(type="date"),
                "payment_method": F(type="str", max_length=32),
                "notes": F(type="str", max_length=4000),
                "tags": F(type="list_str"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="budgets",
            prefix="/finance/budgets",
            model=m.Budget,
            domain="finance",
            search_fields=("name",),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "amount": F(type="float", default=0, ge=0),
                "currency": F(type="str", default="USD", max_length=3),
                "period": F(type="str", default="monthly", max_length=16),
                "start_date": F(type="date"),
                "end_date": F(type="date"),
                "category_id": F(type="uuid"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="savings-goals",
            prefix="/finance/savings",
            model=m.SavingsGoal,
            domain="finance",
            title_field="name",
            search_fields=("name",),
            memory_category="finance",
            memory_kind="goal",
            memory_sensitivity="sensitive",
            fields={
                "name": F(type="str", required=True, max_length=300),
                "target_amount": F(type="float", default=0, ge=0),
                "current_amount": F(type="float", default=0, ge=0),
                "currency": F(type="str", default="USD", max_length=3),
                "target_date": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="recurring-expenses",
            prefix="/finance/recurring",
            model=m.RecurringExpense,
            domain="finance",
            title_field="name",
            search_fields=("name", "notes"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "amount": F(type="float", default=0, ge=0),
                "currency": F(type="str", default="USD", max_length=3),
                "category_id": F(type="uuid"),
                "frequency": F(type="str", default="monthly", max_length=16),
                "next_due": F(type="date"),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )

    # ---------------- Extracurricular ----------------
    R(
        router,
        DomainSpec(
            key="clubs",
            prefix="/extracurricular/clubs",
            model=m.Club,
            domain="extracurricular",
            title_field="name",
            search_fields=("name", "club_type", "role"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "club_type": F(type="str", default="club", max_length=64),
                "role": F(type="str", default="member", max_length=120),
                "started_on": F(type="date"),
                "ended_on": F(type="date"),
                "meeting_frequency": F(type="str", max_length=32),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="organizations",
            prefix="/extracurricular/organizations",
            model=m.Organization,
            domain="extracurricular",
            title_field="name",
            search_fields=("name", "organization_type", "role"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "organization_type": F(type="str", default="organization", max_length=64),
                "role": F(type="str", default="member", max_length=120),
                "started_on": F(type="date"),
                "ended_on": F(type="date"),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="extracurricular-events",
            prefix="/extracurricular/events",
            model=m.ExtracurricularEvent,
            domain="extracurricular",
            search_fields=("title", "notes"),
            order_field="event_date",
            fields={
                "title": _title(),
                "event_date": F(type="datetime", required=True),
                "organization_id": F(type="uuid"),
                "club_id": F(type="uuid"),
                "event_type": F(type="str", default="event", max_length=32),
                "location": F(type="str", max_length=200),
                "role": F(type="str", max_length=120),
                "hours": F(type="float", default=0, ge=0),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="competitions",
            prefix="/extracurricular/competitions",
            model=m.Competition,
            domain="extracurricular",
            title_field="name",
            search_fields=("name", "result", "rank"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "competition_type": F(type="str", default="competition", max_length=32),
                "occurred_on": F(type="date"),
                "organization": F(type="str", max_length=200),
                "role": F(type="str", max_length=120),
                "result": F(type="str", max_length=2000),
                "rank": F(type="str", max_length=32),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="debates",
            prefix="/extracurricular/debates",
            model=m.Debate,
            domain="extracurricular",
            search_fields=("title", "motion"),
            fields={
                "title": _title(),
                "occurred_on": F(type="date"),
                "motion": F(type="str", max_length=2000),
                "role": F(type="str", max_length=120),
                "team": F(type="str", max_length=120),
                "result": F(type="str", max_length=32),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="volunteering",
            prefix="/extracurricular/volunteering",
            model=m.Volunteering,
            domain="extracurricular",
            title_field="organization",
            search_fields=("organization", "description"),
            fields={
                "organization": F(type="str", required=True, max_length=200),
                "role": F(type="str", max_length=120),
                "started_on": F(type="date"),
                "ended_on": F(type="date"),
                "hours": F(type="float", default=0, ge=0),
                "description": F(type="str", max_length=4000),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="achievements",
            prefix="/extracurricular/achievements",
            model=m.Achievement,
            domain="extracurricular",
            search_fields=("title", "description"),
            fields={
                "title": _title(),
                "description": F(type="str", max_length=4000),
                "achieved_on": F(type="date"),
                "category": F(type="str", default="general", max_length=64),
                "evidence_url": F(type="str", max_length=500),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="extracurricular-activities",
            prefix="/extracurricular/activities",
            model=m.Activity,
            domain="extracurricular",
            title_field="name",
            search_fields=("name", "notes"),
            fields={
                "name": F(type="str", required=True, max_length=300),
                "category": F(type="str", default="general", max_length=64),
                "hours": F(type="float", default=0, ge=0),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="participation-history",
            prefix="/extracurricular/participation",
            model=m.ParticipationHistory,
            domain="extracurricular",
            search_fields=("title", "organization"),
            fields={
                "title": _title(),
                "organization": F(type="str", max_length=200),
                "role": F(type="str", max_length=120),
                "started_on": F(type="date"),
                "ended_on": F(type="date"),
                "hours": F(type="float", default=0, ge=0),
                "description": F(type="str", max_length=4000),
            },
        ),
    )

    # ---------------- Goals ----------------
    R(
        router,
        DomainSpec(
            key="goals",
            prefix="/goals",
            model=m.Goal,
            domain="goals",
            search_fields=("title", "description", "domain", "category"),
            memory_category="goals",
            memory_kind="goal",
            fields={
                "title": _title(),
                "description": F(type="str", max_length=8000),
                "domain": F(type="str", default="personal", max_length=60),
                "goal_type": F(type="str", default="short_term", max_length=32),
                "target_date": F(type="date"),
                "progress": F(type="int", default=0, ge=0, le=100),
                "priority": F(type="str", default="medium", max_length=16),
                "category": F(type="str", default="personal", max_length=64),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="goal-milestones",
            prefix="/goals/milestones",
            model=m.GoalMilestone,
            domain="goals",
            search_fields=("title",),
            fields={
                "goal_id": F(type="uuid", required=True),
                "title": _title(),
                "target_date": F(type="date"),
                "weight": F(type="int", default=1, ge=1),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="goal-dependencies",
            prefix="/goals/dependencies",
            model=m.GoalDependency,
            domain="goals",
            title_field="goal_id",
            search_fields=(),
            fields={
                "goal_id": F(type="uuid", required=True),
                "depends_on_goal_id": F(type="uuid", required=True),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="strategic-plans",
            prefix="/goals/strategic-plans",
            model=m.StrategicPlan,
            domain="goals",
            search_fields=("title",),
            fields={
                "title": _title(),
                "horizon": F(type="str", default="yearly", max_length=32),
                "content": F(type="any"),
                "start_date": F(type="date"),
                "end_date": F(type="date"),
                "generated_by": F(type="str", default="user", max_length=16),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="goal-reviews",
            prefix="/goals/reviews",
            model=m.GoalReview,
            domain="goals",
            title_field="goal_id",
            search_fields=("notes", "adjustments"),
            fields={
                "goal_id": F(type="uuid", required=True),
                "review_date": F(type="date"),
                "progress": F(type="int", default=0, ge=0, le=100),
                "notes": F(type="str", max_length=4000),
                "adjustments": F(type="str", max_length=4000),
                "next_actions": F(type="list_str"),
            },
        ),
    )

    # ---------------- Knowledge ----------------
    R(
        router,
        DomainSpec(
            key="knowledge-categories",
            prefix="/knowledge/categories",
            model=m.KnowledgeCategory,
            domain="knowledge",
            title_field="name",
            search_fields=("name", "description"),
            fields={
                "name": F(type="str", required=True, max_length=120),
                "description": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="knowledge-documents",
            prefix="/knowledge/documents",
            model=m.KnowledgeDocument,
            domain="knowledge",
            search_fields=("title", "content", "summary", "source"),
            fields={
                "title": _title(),
                "filename": F(type="str", max_length=255),
                "category_id": F(type="uuid"),
                "tags": F(type="list_str"),
                "summary": F(type="str", max_length=4000),
                "content": F(type="str", max_length=100000),
                "source": F(type="str", default="user", max_length=120),
                "source_ref": F(type="str", max_length=500),
                "kind": F(type="str", default="note", max_length=32),
                "memory_id": F(type="uuid"),
                "document_id": F(type="uuid"),
                "expires_at": F(type="datetime"),
                "retention": F(type="str", default="permanent", max_length=24),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="knowledge-versions",
            prefix="/knowledge/versions",
            model=m.KnowledgeVersion,
            domain="knowledge",
            title_field="title",
            search_fields=("title", "content"),
            fields={
                "document_id": F(type="uuid", required=True),
                "version": F(type="int", default=1, ge=1),
                "title": F(type="str", max_length=300),
                "content": F(type="str", max_length=100000),
                "change_note": F(type="str", max_length=2000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="knowledge-links",
            prefix="/knowledge/links",
            model=m.KnowledgeLink,
            domain="knowledge",
            title_field="title",
            search_fields=("title", "url", "relation"),
            fields={
                "document_id": F(type="uuid", required=True),
                "target_document_id": F(type="uuid"),
                "memory_id": F(type="uuid"),
                "url": F(type="str", max_length=500),
                "relation": F(type="str", default="related", max_length=32),
                "title": F(type="str", max_length=300),
            },
        ),
    )

    # ---------------- Digital life ----------------
    R(
        router,
        DomainSpec(
            key="devices",
            prefix="/digital-life/devices",
            model=m.Device,
            domain="digital_life",
            title_field="name",
            search_fields=("name", "model", "manufacturer"),
            fields={
                "name": F(type="str", required=True, max_length=200),
                "device_type": F(type="str", default="computer", max_length=32),
                "os": F(type="str", max_length=64),
                "manufacturer": F(type="str", max_length=120),
                "model": F(type="str", max_length=120),
                "purchased_on": F(type="date"),
                "warranty_until": F(type="date"),
                "location": F(type="str", max_length=120),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="applications",
            prefix="/digital-life/applications",
            model=m.Application,
            domain="digital_life",
            title_field="name",
            search_fields=("name", "vendor", "category"),
            fields={
                "name": F(type="str", required=True, max_length=200),
                "vendor": F(type="str", max_length=120),
                "version": F(type="str", max_length=32),
                "platform": F(type="str", max_length=32),
                "category": F(type="str", max_length=64),
                "license_status": F(type="str", max_length=32),
                "installed_on": F(type="date"),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="software-inventory",
            prefix="/digital-life/software",
            model=m.SoftwareInventoryItem,
            domain="digital_life",
            title_field="name",
            search_fields=("name", "vendor"),
            fields={
                "name": F(type="str", required=True, max_length=200),
                "vendor": F(type="str", max_length=120),
                "version": F(type="str", max_length=32),
                "platform": F(type="str", max_length=32),
                "license_status": F(type="str", max_length=32),
                "install_location_alias": F(type="str", max_length=120),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="accounts-metadata",
            prefix="/digital-life/accounts",
            model=m.AccountMetadata,
            domain="digital_life",
            title_field="service_name",
            search_fields=("service_name", "account_label", "purpose"),
            fields={
                "service_name": F(type="str", required=True, max_length=120),
                "account_label": F(type="str", max_length=120),
                "account_type": F(type="str", default="personal", max_length=32),
                "purpose": F(type="str", max_length=2000),
                "two_factor_enabled": F(type="bool", default=False),
                "last_reviewed": F(type="date"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="cloud-resources",
            prefix="/digital-life/cloud",
            model=m.CloudResource,
            domain="digital_life",
            title_field="name",
            search_fields=("name", "provider", "resource_type"),
            fields={
                "provider": F(type="str", max_length=32),
                "resource_type": F(type="str", max_length=32),
                "name": F(type="str", required=True, max_length=200),
                "region": F(type="str", max_length=32),
                "cost_estimate": F(type="float", default=0, ge=0),
                "tags": F(type="list_str"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="domains",
            prefix="/digital-life/domains",
            model=m.DomainRecord,
            domain="digital_life",
            title_field="domain",
            search_fields=("domain", "registrar", "purpose"),
            order_field="expires_on",
            fields={
                "domain": F(type="str", required=True, max_length=255),
                "registrar": F(type="str", max_length=120),
                "registered_on": F(type="date"),
                "expires_on": F(type="date"),
                "auto_renew": F(type="bool", default=False),
                "dns_provider": F(type="str", max_length=120),
                "purpose": F(type="str", max_length=2000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="websites",
            prefix="/digital-life/websites",
            model=m.Website,
            domain="digital_life",
            title_field="name",
            search_fields=("name", "url", "purpose"),
            fields={
                "name": F(type="str", required=True, max_length=200),
                "url": F(type="str", max_length=500),
                "purpose": F(type="str", max_length=2000),
                "platform": F(type="str", max_length=32),
                "repository_url": F(type="str", max_length=500),
                "domain_id": F(type="uuid"),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="servers",
            prefix="/digital-life/servers",
            model=m.Server,
            domain="digital_life",
            title_field="name",
            search_fields=("name", "role", "os"),
            fields={
                "name": F(type="str", required=True, max_length=200),
                "role": F(type="str", max_length=120),
                "os": F(type="str", max_length=64),
                "location": F(type="str", max_length=120),
                "environment": F(type="str", default="production", max_length=32),
                "notes": F(type="str", max_length=4000),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="development-environments",
            prefix="/digital-life/dev-environments",
            model=m.DevelopmentEnvironment,
            domain="digital_life",
            title_field="name",
            search_fields=("name", "environment_type"),
            fields={
                "name": F(type="str", required=True, max_length=200),
                "environment_type": F(type="str", default="local", max_length=32),
                "os": F(type="str", max_length=64),
                "tools": F(type="list_str"),
                "project_id": F(type="uuid"),
                "path_alias": F(type="str", max_length=120),
            },
        ),
    )
    R(
        router,
        DomainSpec(
            key="subscriptions",
            prefix="/digital-life/subscriptions",
            model=m.Subscription,
            domain="digital_life",
            title_field="name",
            search_fields=("name", "vendor", "category"),
            order_field="next_renewal",
            fields={
                "name": F(type="str", required=True, max_length=300),
                "vendor": F(type="str", max_length=120),
                "category": F(type="str", max_length=64),
                "amount": F(type="float", default=0, ge=0),
                "currency": F(type="str", default="USD", max_length=3),
                "billing_cycle": F(type="str", default="monthly", max_length=16),
                "next_renewal": F(type="date"),
                "url": F(type="str", max_length=500),
            },
        ),
    )
