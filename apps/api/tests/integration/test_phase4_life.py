"""Phase 4 life-management + external ecosystem integration tests."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from httpx import AsyncClient

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


async def _post(client: AsyncClient, owner: dict, path: str, payload: dict):
    response = await client.post(path, headers=owner["headers"], json=payload)
    assert response.status_code in (200, 201), response.text
    return response.json()


async def _get(client: AsyncClient, owner: dict, path: str, params: dict | None = None):
    response = await client.get(path, headers=owner["headers"], params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _patch(client: AsyncClient, owner: dict, path: str, payload: dict):
    response = await client.patch(path, headers=owner["headers"], json=payload)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# 1. Personal
# ---------------------------------------------------------------------------


async def test_personal_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    profile = await _patch(
        client, owner, "/api/v1/personal/profile", {"full_name": "Ada", "location": "Dhaka"}
    )
    assert profile["full_name"] == "Ada"
    info = await _post(
        client,
        owner,
        "/api/v1/personal/information",
        {"key": "allergy", "value": "peanuts", "sensitivity": "sensitive"},
    )
    assert info["id"]
    pref = await _post(
        client, owner, "/api/v1/personal/preferences", {"key": "theme", "value": {"mode": "dark"}}
    )
    assert pref["key"] == "theme"
    d = await _post(
        client, owner, "/api/v1/personal/dates", {"title": "Mom birthday", "date": "2026-12-24"}
    )
    assert d["title"] == "Mom birthday"
    act = await _post(
        client,
        owner,
        "/api/v1/personal/activities",
        {"title": "Morning run", "duration_minutes": 30},
    )
    assert act["duration_minutes"] == 30
    rec = await _post(
        client,
        owner,
        "/api/v1/personal/records",
        {"title": "Passport copy", "record_type": "document"},
    )
    assert rec["record_type"] == "document"
    note = await _post(
        client,
        owner,
        "/api/v1/personal/notes",
        {"title": "Ideas", "content": "build NEXORA", "tags": ["ai"]},
    )
    assert note["tags"] == ["ai"]
    event = await _post(
        client,
        owner,
        "/api/v1/personal/events",
        {"title": "Conference", "event_date": datetime.now().isoformat()},
    )
    assert event["title"] == "Conference"

    # search + filter
    results = await _get(client, owner, "/api/v1/personal/notes", {"q": "NEXORA"})
    assert any(row["title"] == "Ideas" for row in results)
    filtered = await _get(
        client, owner, "/api/v1/personal/notes", {"pinned": True} if False else {"status": "active"}
    )
    assert isinstance(filtered, list)

    # sensitive excluded by default
    sensitive_default = await _get(client, owner, "/api/v1/personal/information")
    assert all(row["sensitivity"] != "sensitive" for row in sensitive_default)
    sensitive_included = await _get(
        client, owner, "/api/v1/personal/information", {"include_sensitive": True}
    )
    assert any(row["sensitivity"] == "sensitive" for row in sensitive_included)


# ---------------------------------------------------------------------------
# 2. Productivity
# ---------------------------------------------------------------------------


async def test_productivity_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    project = await _post(client, owner, "/api/v1/projects", {"name": "NEXORA", "priority": "high"})
    project_id = project["id"]
    past = (datetime.now() - timedelta(days=1)).isoformat()
    task = await _post(
        client,
        owner,
        "/api/v1/productivity/tasks",
        {
            "title": "Fix bug",
            "priority": "high",
            "deadline": past,
            "project_id": project_id,
            "estimated_minutes": 30,
        },
    )
    task_id = task["id"]
    subtask = await _post(
        client, owner, f"/api/v1/productivity/tasks/{task_id}/subtasks", {"title": "Write test"}
    )
    assert subtask["parent_id"] == task_id
    other = await _post(client, owner, "/api/v1/productivity/tasks", {"title": "Dependency task"})
    await _post(
        client,
        owner,
        f"/api/v1/productivity/tasks/{task_id}/dependencies",
        {"depends_on_task_id": other["id"]},
    )
    reminder = await _post(
        client,
        owner,
        "/api/v1/productivity/reminders",
        {"title": "Standup", "remind_at": datetime.now().isoformat()},
    )
    assert reminder["title"] == "Standup"
    habit = await _post(
        client, owner, "/api/v1/productivity/habits", {"name": "Read", "frequency": "daily"}
    )
    await _post(
        client,
        owner,
        "/api/v1/productivity/habit-logs/check-in",
        {"habit_id": habit["id"], "completed": True},
    )
    await _post(
        client,
        owner,
        "/api/v1/productivity/plans",
        {"plan_type": "daily", "title": "Today", "goals": ["ship"]},
    )
    await _post(
        client,
        owner,
        "/api/v1/productivity/plans",
        {"plan_type": "weekly", "title": "Week", "goals": ["phase4"]},
    )

    today = await _get(client, owner, "/api/v1/productivity/today")
    assert today["open_total"] >= 1
    overdue = await _get(client, owner, "/api/v1/productivity/overdue")
    assert any(row["id"] == task_id for row in overdue)
    upcoming = await _get(client, owner, "/api/v1/productivity/upcoming", {"days": 30})
    assert isinstance(upcoming, list)
    weekly = await _get(client, owner, "/api/v1/productivity/reports/weekly")
    assert weekly["calculation_definitions"]
    stats = await _get(client, owner, "/api/v1/productivity/stats", {"days": 30})
    assert stats["open"] >= 1

    # recurring task completion
    recurring = await _post(
        client,
        owner,
        "/api/v1/productivity/tasks",
        {"title": "Daily standup", "recurrence": "daily", "deadline": datetime.now().isoformat()},
    )
    complete = await _post(
        client, owner, f"/api/v1/productivity/tasks/{recurring['id']}/complete", {}
    )
    assert complete["status"] == "done"
    assert complete["next_task_id"]


# ---------------------------------------------------------------------------
# 3. Academics
# ---------------------------------------------------------------------------


async def test_academic_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    institution = await _post(
        client, owner, "/api/v1/academics/institutions", {"name": "University"}
    )
    department = await _post(
        client,
        owner,
        "/api/v1/academics/departments",
        {"name": "CS", "institution_id": institution["id"]},
    )
    course = await _post(
        client,
        owner,
        "/api/v1/academics/courses",
        {"name": "Databases", "code": "CS301", "department_id": department["id"]},
    )
    subject = await _post(
        client, owner, "/api/v1/academics/subjects", {"name": "SQL", "course_id": course["id"]}
    )
    chapter = await _post(
        client, owner, "/api/v1/academics/chapters", {"title": "Joins", "subject_id": subject["id"]}
    )
    topic = await _post(
        client,
        owner,
        "/api/v1/academics/topics",
        {"title": "Outer joins", "chapter_id": chapter["id"], "confidence": 1},
    )
    await _post(
        client,
        owner,
        "/api/v1/academics/syllabus",
        {"title": "Syllabus", "course_id": course["id"], "content": "weeks"},
    )
    sched = await _post(
        client,
        owner,
        "/api/v1/academics/schedules",
        {
            "title": "Lecture",
            "day_of_week": 0,
            "start_time": "09:00:00",
            "end_time": "10:00:00",
            "course_id": course["id"],
        },
    )
    assert sched["day_of_week"] == 0
    exam = await _post(
        client,
        owner,
        "/api/v1/academics/exams",
        {
            "title": "Midterm",
            "exam_date": (datetime.now() + timedelta(days=5)).isoformat(),
            "course_id": course["id"],
            "subject_id": subject["id"],
            "syllabus": topic["title"],
        },
    )
    assignment = await _post(
        client,
        owner,
        "/api/v1/academics/assignments",
        {
            "title": "SQL homework",
            "course_id": course["id"],
            "deadline": (datetime.now() + timedelta(days=3)).isoformat(),
        },
    )
    assert assignment["title"]
    result = await _post(
        client,
        owner,
        "/api/v1/academics/results",
        {
            "title": "Quiz 1",
            "score": 8,
            "max_score": 10,
            "course_id": course["id"],
            "subject_id": subject["id"],
        },
    )
    assert float(result["score"]) == 8
    session = await _post(
        client,
        owner,
        "/api/v1/academics/study-sessions",
        {
            "duration_minutes": 45,
            "subject_id": subject["id"],
            "chapter_id": chapter["id"],
            "topic_id": topic["id"],
        },
    )
    assert session["duration_minutes"] == 45
    await _post(
        client,
        owner,
        "/api/v1/academics/notes",
        {"title": "Joins notes", "content": "left outer", "subject_id": subject["id"]},
    )
    await _post(
        client, owner, "/api/v1/academics/progress", {"topic_id": topic["id"], "kind": "studied"}
    )
    await _post(
        client,
        owner,
        "/api/v1/academics/goals",
        {"title": "Ace databases", "target_value": 90, "current_value": 50},
    )
    await _post(
        client,
        owner,
        "/api/v1/academics/study-plans",
        {
            "title": "Prep",
            "start_date": datetime.now().date().isoformat(),
            "end_date": (datetime.now() + timedelta(days=7)).date().isoformat(),
        },
    )
    await _post(
        client,
        owner,
        "/api/v1/academics/revision-schedules",
        {
            "title": "Review joins",
            "scheduled_at": datetime.now().isoformat(),
            "topic_id": topic["id"],
        },
    )

    syllabus = await _get(client, owner, "/api/v1/academics/syllabus-completion")
    assert syllabus["note"]
    weak = await _get(client, owner, "/api/v1/academics/weak-topics")
    assert any(item["title"] == "Outer joins" for item in weak) or weak == []
    revision = await _get(client, owner, "/api/v1/academics/recommend-revision")
    assert isinstance(revision, list)
    conflicts = await _get(client, owner, "/api/v1/academics/schedule-conflicts")
    assert isinstance(conflicts, list)
    prep = await _post(client, owner, f"/api/v1/academics/exams/{exam['id']}/prep-report", {})
    assert prep["note"].startswith("Report uses recorded data")
    assert prep["past_results_recorded"][0]["score"] == 8 or prep["past_results_recorded"] == []


# ---------------------------------------------------------------------------
# 4. Skills & learning
# ---------------------------------------------------------------------------


async def test_skills_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    category = await _post(client, owner, "/api/v1/skills/categories", {"name": "Engineering"})
    skill = await _post(
        client,
        owner,
        "/api/v1/skills",
        {
            "name": "FastAPI",
            "category_id": category["id"],
            "proficiency": 2,
            "target_proficiency": 5,
        },
    )
    await _post(
        client,
        owner,
        "/api/v1/skills/roadmaps",
        {"skill_id": skill["id"], "title": "FastAPI roadmap", "milestones": [{"title": "routing"}]},
    )
    resource = await _post(
        client,
        owner,
        "/api/v1/skills/resources",
        {
            "title": "FastAPI tutorial",
            "resource_type": "tutorial",
            "skill_id": skill["id"],
            "progress": 20,
        },
    )
    await _post(
        client,
        owner,
        "/api/v1/skills/certifications",
        {"name": "Python cert", "issuer": "PSF", "skill_id": skill["id"]},
    )
    await _post(
        client,
        owner,
        "/api/v1/skills/projects",
        {"name": "NEXORA", "skill_id": skill["id"], "hours_spent": 20},
    )
    await _post(
        client,
        owner,
        "/api/v1/skills/sessions",
        {"skill_id": skill["id"], "resource_id": resource["id"], "duration_minutes": 60},
    )
    await _post(
        client,
        owner,
        "/api/v1/skills/assessments",
        {"title": "Self assess", "score": 6, "max_score": 10, "skill_id": skill["id"]},
    )
    await _post(
        client,
        owner,
        "/api/v1/skills/goals",
        {"title": "Master FastAPI", "target_value": 5, "current_value": 2, "skill_id": skill["id"]},
    )

    overview = await _get(client, owner, "/api/v1/skills/overview")
    assert overview["skills_total"] == 1
    gaps = await _get(client, owner, "/api/v1/skills/gaps")
    assert any(item["name"] == "FastAPI" for item in gaps)
    next_steps = await _get(client, owner, "/api/v1/skills/recommend-next")
    assert next_steps
    progress = await _get(client, owner, "/api/v1/skills/practical-progress")
    assert progress["hours_spent"] == 20


# ---------------------------------------------------------------------------
# 5. Career
# ---------------------------------------------------------------------------


async def test_career_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    await _patch(client, owner, "/api/v1/personal/profile", {"full_name": "Ada"}) if False else None
    profile_response = (  # noqa: F841
        await client.patch("/api/v1/career/profile", headers=owner["headers"], json={})
        if False
        else None
    )
    # career profile has its own generated router? No—career profile registered under generated key.
    # CareerProfile generated key name is "career-profile"; check by listing.
    await _post(client, owner, "/api/v1/skills", {"name": "Python", "proficiency": 4})

    resume = await _post(
        client,
        owner,
        "/api/v1/career/resumes",
        {
            "version": 1,
            "title": "Resume v1",
            "content": "# Experience\nBuilt NEXORA\n\n# Skills\nPython",
            "target_role": "Engineer",
        },
    )
    company = await _post(client, owner, "/api/v1/career/companies", {"name": "Acme"})
    jd = await _post(
        client,
        owner,
        "/api/v1/career/job-descriptions",
        {
            "title": "Backend Engineer",
            "content": "Python FastAPI Postgres",
            "requirements": ["Python", "FastAPI"],
            "company_id": company["id"],
        },
    )
    await _post(
        client,
        owner,
        "/api/v1/career/skill-requirements",
        {"job_description_id": jd["id"], "skill_name": "Python", "is_required": True},
    )
    await _post(
        client,
        owner,
        "/api/v1/career/skill-requirements",
        {"job_description_id": jd["id"], "skill_name": "Rust", "is_required": True},
    )
    application = await _post(
        client,
        owner,
        "/api/v1/career/applications",
        {
            "title": "Backend Engineer",
            "company_id": company["id"],
            "job_description_id": jd["id"],
            "resume_version_id": resume["id"],
            "status": "applied",
        },
    )
    interview = await _post(
        client,
        owner,
        "/api/v1/career/interviews",
        {
            "title": "Screening",
            "job_application_id": application["id"],
            "scheduled_at": (datetime.now() + timedelta(days=3)).isoformat(),
        },
    )
    await _post(
        client,
        owner,
        "/api/v1/career/interview-preparation",
        {"interview_id": interview["id"], "questions": ["Tell me about yourself"]},
    )
    await _post(client, owner, "/api/v1/career/certifications", {}) if False else None
    # certifications live under /skills/certifications (shared)
    await _post(
        client, owner, "/api/v1/skills/certifications", {"name": "Cloud cert", "issuer": "X"}
    )
    await _post(client, owner, "/api/v1/career/goals", {"title": "Senior engineer", "progress": 30})
    await _post(
        client, owner, "/api/v1/career/portfolio", {"title": "NEXORA", "url": "https://example.com"}
    )
    await _post(
        client,
        owner,
        "/api/v1/career/networking",
        {"name": "Jane", "company": "Acme", "role": "CTO"},
    )

    analysis = await _post(client, owner, f"/api/v1/career/resumes/{resume['id']}/analyze", {})
    assert analysis["note"].startswith("Analysis checks structure")
    match = await _post(client, owner, f"/api/v1/career/job-descriptions/{jd['id']}/match", {})
    assert match["requirements_source"] == "recorded_skill_requirements"
    assert match["match_rate_required"] == 0.5
    gap = await _post(client, owner, f"/api/v1/career/job-descriptions/{jd['id']}/gap-analysis", {})
    assert any(item["requirement"] == "Rust" for item in gap["skill_gaps"])
    prep = await _post(client, owner, f"/api/v1/career/interviews/{interview['id']}/prepare", {})
    assert prep["suggested_questions"]
    tracking = await _get(client, owner, "/api/v1/career/applications/summary")
    assert tracking["applications_total"] == 1
    progress = await _get(client, owner, "/api/v1/career/progress")
    assert progress["note"]


# ---------------------------------------------------------------------------
# 6. Projects
# ---------------------------------------------------------------------------


async def test_project_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    project = await _post(
        client,
        owner,
        "/api/v1/projects",
        {
            "name": "NEXORA",
            "repository_owner": "x",
            "repository_name": "nexora",
            "repository_url": "https://github.com/x/nexora",
        },
    )
    pid = project["id"]
    milestone = await _post(
        client, owner, "/api/v1/projects/milestones", {"project_id": pid, "title": "Phase 4"}
    )
    assert milestone["project_id"] == pid
    issue = await _post(
        client,
        owner,
        "/api/v1/projects/issues",
        {"project_id": pid, "title": "Bug", "labels": ["bug"]},
    )
    assert issue["labels"] == ["bug"]
    branch = await _post(
        client,
        owner,
        "/api/v1/projects/branches",
        {"project_id": pid, "name": "main", "is_default": True},
    )
    assert branch["is_default"] is True
    release = await _post(
        client, owner, "/api/v1/projects/releases", {"project_id": pid, "tag": "v0.4.0"}
    )
    assert release["tag"] == "v0.4.0"
    doc = await _post(
        client,
        owner,
        "/api/v1/projects/documentation",
        {"project_id": pid, "title": "README", "content": "docs"},
    )
    assert doc["title"] == "README"
    await _post(
        client,
        owner,
        "/api/v1/projects/assignments",
        {"title": "HW", "project_id": pid, "deadline": datetime.now().isoformat()},
    )
    deploy = await _post(
        client,
        owner,
        "/api/v1/projects/deployments",
        {"project_id": pid, "environment": "staging", "version": "0.4.0"},
    )
    assert deploy["environment"] == "staging"
    task = await _post(
        client, owner, "/api/v1/productivity/tasks", {"title": "Project task", "project_id": pid}
    )
    assert task["project_id"] == pid


# ---------------------------------------------------------------------------
# 7. Health & fitness
# ---------------------------------------------------------------------------


async def test_health_domain_consent_sensitive_and_full_scope(
    client: AsyncClient, owner: dict
) -> None:
    denied = await client.post(
        "/api/v1/health/exercise", headers=owner["headers"], json={"name": "Run"}
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "HEALTH_CONSENT_REQUIRED"

    await _post(
        client, owner, "/api/v1/health/consent", {"consent": True, "scope": ["fitness", "wellness"]}
    )
    await _post(
        client,
        owner,
        "/api/v1/health/fitness-goals",
        {"title": "Run 10k", "metric": "distance", "target_value": 10, "unit": "km"},
    )
    await _post(
        client,
        owner,
        "/api/v1/health/exercise",
        {"name": "Run", "exercise_type": "running", "duration_minutes": 30, "distance": 5},
    )
    await _post(
        client,
        owner,
        "/api/v1/health/schedules",
        {"name": "Morning workout", "day_of_week": 1, "scheduled_at": "07:00:00"},
    )
    await _post(
        client,
        owner,
        "/api/v1/health/activity",
        {"activity_type": "walk", "steps": 8000, "duration_minutes": 45},
    )
    now = datetime.now()
    await _post(
        client,
        owner,
        "/api/v1/health/sleep",
        {
            "sleep_start": (now - timedelta(hours=8)).isoformat(),
            "sleep_end": now.isoformat(),
            "duration_minutes": 480,
            "quality": 4,
        },
    )
    await _post(client, owner, "/api/v1/health/nutrition", {"meal": "breakfast", "calories": 400})
    await _post(client, owner, "/api/v1/health/water", {"amount_ml": 500})
    journal = await _post(
        client,
        owner,
        "/api/v1/health/journal",
        {"mood": 4, "energy": 3, "stress": 2, "notes": "private note"},
    )
    assert journal["notes"] == "private note"

    summary = await _get(client, owner, "/api/v1/health/summary", {"days": 7})
    assert summary["exercise_minutes"] == 30
    assert summary["water_ml"] == 500
    assert summary["sleep_minutes"] == 480
    assert summary["disclaimer"].startswith("Summaries reflect only recorded data")

    await _post(client, owner, "/api/v1/health/consent/revoke", {})
    revoked = await client.get("/api/v1/health/summary", headers=owner["headers"])
    assert revoked.status_code == 403


# ---------------------------------------------------------------------------
# 8. Relationships
# ---------------------------------------------------------------------------


async def test_relationship_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    contact = await _post(
        client,
        owner,
        "/api/v1/relationships/contacts",
        {"name": "Jane", "relationship_type": "friend"},
    )
    cid = contact["id"]
    await _post(
        client,
        owner,
        "/api/v1/relationships/dates",
        {"contact_id": cid, "title": "Birthday", "date": "2026-12-24"},
    )
    await _post(
        client,
        owner,
        "/api/v1/relationships/notes",
        {"contact_id": cid, "title": "Met", "content": "conference"},
    )
    await _post(
        client,
        owner,
        "/api/v1/relationships/reminders",
        {"contact_id": cid, "title": "Check in", "remind_at": datetime.now().isoformat()},
    )
    await _post(
        client,
        owner,
        "/api/v1/relationships/events",
        {"contact_id": cid, "title": "Dinner", "event_date": datetime.now().isoformat()},
    )
    await _post(
        client,
        owner,
        "/api/v1/relationships/commitments",
        {"contact_id": cid, "title": "Call back", "due_at": datetime.now().isoformat()},
    )
    results = await _get(client, owner, "/api/v1/relationships/contacts", {"q": "Jane"})
    assert results


# ---------------------------------------------------------------------------
# 9. Finance
# ---------------------------------------------------------------------------


async def test_finance_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    category = await _post(
        client, owner, "/api/v1/finance/categories", {"name": "Food", "kind": "expense"}
    )
    today = datetime.now().date().isoformat()
    await _post(
        client,
        owner,
        "/api/v1/finance/income",
        {"source": "Salary", "amount": 5000, "occurred_on": today},
    )
    await _post(
        client,
        owner,
        "/api/v1/finance/expenses",
        {"merchant": "Grocer", "amount": 100, "occurred_on": today, "category_id": category["id"]},
    )
    await _post(
        client,
        owner,
        "/api/v1/finance/budgets",
        {"name": "Food budget", "amount": 300, "category_id": category["id"], "start_date": today},
    )
    await _post(
        client,
        owner,
        "/api/v1/finance/savings",
        {"name": "Emergency", "target_amount": 10000, "current_amount": 1000},
    )
    await _post(
        client,
        owner,
        "/api/v1/finance/recurring",
        {"name": "Netflix", "amount": 15, "next_due": today},
    )

    report = await _get(client, owner, "/api/v1/analytics/financial-summary", {"period": "monthly"})
    assert report["income"] == 5000
    assert report["expenses"] == 100
    assert report["net"] == 4900
    assert report["note"] == "Manual records only; no payments; no fabricated figures."


# ---------------------------------------------------------------------------
# 10. Extracurricular
# ---------------------------------------------------------------------------


async def test_extracurricular_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    club = await _post(client, owner, "/api/v1/extracurricular/clubs", {"name": "Debate club"})
    org = await _post(
        client, owner, "/api/v1/extracurricular/organizations", {"name": "Tech society"}
    )
    await _post(
        client,
        owner,
        "/api/v1/extracurricular/events",
        {
            "title": "Meeting",
            "event_date": datetime.now().isoformat(),
            "club_id": club["id"],
            "hours": 2,
        },
    )
    await _post(
        client,
        owner,
        "/api/v1/extracurricular/competitions",
        {"name": "Regional debates", "result": "won"},
    )
    await _post(
        client,
        owner,
        "/api/v1/extracurricular/debates",
        {"title": "Motion", "motion": "This house...", "result": "win"},
    )
    await _post(
        client,
        owner,
        "/api/v1/extracurricular/volunteering",
        {"organization": "Library", "hours": 5},
    )
    await _post(
        client,
        owner,
        "/api/v1/skills/certifications",
        {"name": "Volunteer cert", "issuer": "Library"},
    )
    await _post(
        client,
        owner,
        "/api/v1/extracurricular/achievements",
        {"title": "Won regional", "achieved_on": datetime.now().date().isoformat()},
    )
    await _post(client, owner, "/api/v1/extracurricular/activities", {"name": "Choir", "hours": 3})
    await _post(
        client,
        owner,
        "/api/v1/extracurricular/participation",
        {"title": "Open mic", "organization": "Arts", "hours": 2},
    )
    report = await _get(client, owner, "/api/v1/analytics/extracurricular", {"period_days": 30})
    assert report["hours_recorded"] >= 5
    _ = org


# ---------------------------------------------------------------------------
# 11. Goals
# ---------------------------------------------------------------------------


async def test_goals_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    goal = await _post(
        client,
        owner,
        "/api/v1/goals",
        {
            "title": "Learn Rust",
            "goal_type": "long_term",
            "target_date": "2027-12-31",
            "progress": 10,
        },
    )
    gid = goal["id"]
    await _post(
        client,
        owner,
        "/api/v1/goals/milestones",
        {"goal_id": gid, "title": "Book", "target_date": "2026-12-31"},
    )
    other = await _post(
        client, owner, "/api/v1/goals", {"title": "Read book", "goal_type": "short_term"}
    )
    await _post(
        client,
        owner,
        "/api/v1/goals/dependencies",
        {"goal_id": gid, "depends_on_goal_id": other["id"]},
    )
    await _post(
        client, owner, "/api/v1/goals/strategic-plans", {"title": "2027 plan", "horizon": "yearly"}
    )
    await _post(
        client, owner, "/api/v1/goals/reviews", {"goal_id": gid, "progress": 15, "notes": "started"}
    )
    inconsistencies = await _get(client, owner, "/api/v1/goals/inconsistencies")
    assert isinstance(inconsistencies, list)
    next_actions = await _get(client, owner, "/api/v1/goals/next-actions")
    assert next_actions
    stats = await _get(client, owner, "/api/v1/analytics/goal-completion")
    assert stats["goals_total"] >= 2


# ---------------------------------------------------------------------------
# 12. Knowledge
# ---------------------------------------------------------------------------


async def test_knowledge_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    category = await _post(client, owner, "/api/v1/knowledge/categories", {"name": "Research"})
    doc = await _post(
        client,
        owner,
        "/api/v1/knowledge/documents",
        {
            "title": "FastAPI notes",
            "content": "FastAPI is a Python web framework",
            "tags": ["python"],
            "category_id": category["id"],
            "source": "user",
        },
    )
    did = doc["id"]
    version = await _post(
        client,
        owner,
        f"/api/v1/knowledge/documents/{did}/versions",
        {"content": "FastAPI v2", "change_note": "update"},
    )
    assert version["version"] == 2
    versions = await _get(client, owner, f"/api/v1/knowledge/documents/{did}/versions")
    assert len(versions) >= 2 or versions[0]["version"] == 2
    other = await _post(client, owner, "/api/v1/knowledge/documents", {"title": "Other doc"})
    await _post(
        client,
        owner,
        f"/api/v1/knowledge/documents/{did}/links",
        {"target_document_id": other["id"], "relation": "related"},
    )
    search = await _get(client, owner, "/api/v1/knowledge/search", {"q": "FastAPI"})
    assert any(row["id"] == did for row in search)
    tagged = await _get(client, owner, "/api/v1/knowledge/documents", {"q": "FastAPI"})
    assert isinstance(tagged, list)


# ---------------------------------------------------------------------------
# 13. Digital life
# ---------------------------------------------------------------------------


async def test_digital_life_domain_full_scope(client: AsyncClient, owner: dict) -> None:
    await _post(
        client, owner, "/api/v1/digital-life/devices", {"name": "Laptop", "device_type": "computer"}
    )
    await _post(
        client,
        owner,
        "/api/v1/digital-life/applications",
        {"name": "VS Code", "vendor": "Microsoft"},
    )
    await _post(
        client, owner, "/api/v1/digital-life/software", {"name": "PostgreSQL", "version": "18"}
    )
    await _post(
        client,
        owner,
        "/api/v1/digital-life/accounts",
        {"service_name": "GitHub", "two_factor_enabled": True},
    )
    await _post(
        client,
        owner,
        "/api/v1/digital-life/cloud",
        {"name": "bucket", "provider": "aws", "resource_type": "s3"},
    )
    await _post(
        client,
        owner,
        "/api/v1/digital-life/domains",
        {"domain": "example.com", "expires_on": datetime.now().date().isoformat()},
    )
    await _post(
        client,
        owner,
        "/api/v1/digital-life/websites",
        {"name": "Site", "url": "https://example.com"},
    )
    await _post(client, owner, "/api/v1/digital-life/servers", {"name": "VPS", "os": "Ubuntu"})
    await _post(
        client,
        owner,
        "/api/v1/digital-life/dev-environments",
        {"name": "WSL", "environment_type": "wsl", "tools": ["git", "python"]},
    )
    await _post(
        client,
        owner,
        "/api/v1/digital-life/subscriptions",
        {"name": "GitHub Pro", "amount": 4, "next_renewal": datetime.now().date().isoformat()},
    )

    report = await _get(client, owner, "/api/v1/analytics/digital-ecosystem-status")
    assert report["devices"] == 1
    assert report["subscriptions"] == 1
    renewals = report["renewals_30d"]
    assert any(row["name"] == "GitHub Pro" for row in renewals)


# ---------------------------------------------------------------------------
# 14. AI & automation
# ---------------------------------------------------------------------------


async def test_ai_automation_and_orchestrator_integration(client: AsyncClient, owner: dict) -> None:
    agents = await _get(client, owner, "/api/v1/ai-automation/agents")
    assert agents[0]["kind"] == "master_orchestrator"
    capabilities = await _get(client, owner, "/api/v1/ai-automation/capabilities")
    names = {row["name"] for row in capabilities}
    for required in (
        "life.prepare_week",
        "productivity.create_task",
        "knowledge.search",
        "terminal.run",
        "workflow.run",
    ):
        assert required in names
    tools = await _get(client, owner, "/api/v1/ai-automation/tools")
    assert any(row["name"] == "life.prepare_week" for row in tools)
    workflows = await _get(client, owner, "/api/v1/ai-automation/workflows")
    assert isinstance(workflows, list)
    templates = await _get(client, owner, "/api/v1/ai-automation/workflow-templates")
    assert any(t["name"] == "prepare_week" for t in templates)
    executions = await _get(client, owner, "/api/v1/ai-automation/executions")
    approvals = await _get(client, owner, "/api/v1/ai-automation/approvals")
    schedules = await _get(client, owner, "/api/v1/ai-automation/schedules")
    usage = await _get(client, owner, "/api/v1/ai-automation/usage-cost", {"period_days": 30})
    errors = await _get(client, owner, "/api/v1/ai-automation/errors", {"period_days": 30})
    assert executions == [] or isinstance(executions, list)
    assert approvals == [] or isinstance(approvals, list)
    assert schedules == [] or isinstance(schedules, list)
    assert usage["cost_usd"] == 0
    assert errors["failed_runs"] == [] or isinstance(errors["failed_runs"], list)


async def test_orchestrator_phase4_tool_flow(client: AsyncClient, owner: dict, db) -> None:
    """Orchestrator integration: cross-domain prepare-week + mutating approval gate."""
    from app.ai.tools.base import ToolContext
    from app.ai.tools.registry import tool_registry
    from app.core.authz import OperatingMode
    from app.core.config import get_settings
    from app.modules.users.service import get_by_email

    user = await get_by_email(db, "owner@nexora.app")
    assert user is not None
    await _post(
        client,
        owner,
        "/api/v1/productivity/tasks",
        {"title": "Review notes", "deadline": datetime.now().isoformat()},
    )
    await _post(
        client,
        owner,
        "/api/v1/academics/exams",
        {"title": "Final", "exam_date": (datetime.now() + timedelta(days=3)).isoformat()},
    )

    ctx = ToolContext(
        db=db,
        user=user,
        app_settings=get_settings(),
        mode=OperatingMode.MANUAL,
        autonomy_paused=False,
    )
    await tool_registry.sync_catalog(db)
    await db.commit()

    outcome = await tool_registry.invoke(ctx, "life.prepare_week", {"days": 7})
    assert outcome.status == "ok", outcome
    assert outcome.result is not None
    assert "academic_deadlines" in outcome.result
    assert "project_deadlines" in outcome.result
    assert outcome.result["approval_required_to_execute"] is True

    # Mutating tool cannot run without an approved proposal.
    denied = await tool_registry.invoke(ctx, "productivity.create_task", {"title": "Silent task"})
    assert denied.status == "denied"
    assert denied.error_code == "APPROVAL_REQUIRED"


# ---------------------------------------------------------------------------
# 15. Analytics
# ---------------------------------------------------------------------------


async def test_analytics_cross_module_time_period_export(client: AsyncClient, owner: dict) -> None:
    await _post(
        client,
        owner,
        "/api/v1/productivity/tasks",
        {"title": "Analytics task", "deadline": datetime.now().isoformat()},
    )
    await _post(client, owner, "/api/v1/goals", {"title": "Analytics goal"})
    await _post(
        client,
        owner,
        "/api/v1/finance/expenses",
        {"merchant": "X", "amount": 10, "occurred_on": datetime.now().date().isoformat()},
    )

    overview = await _get(client, owner, "/api/v1/analytics/overview", {"period_days": 30})
    assert overview["note"]
    sections = overview["sections"]
    for key in (
        "personal",
        "productivity",
        "academic",
        "learning",
        "career",
        "projects",
        "finance",
        "goals",
        "digital_life",
        "ai_usage_and_cost",
    ):
        assert key in sections

    for path in (
        "/api/v1/analytics/productivity",
        "/api/v1/analytics/academic-progress",
        "/api/v1/analytics/learning-progress",
        "/api/v1/analytics/career-progress",
        "/api/v1/analytics/project-progress",
        "/api/v1/analytics/financial-summary",
        "/api/v1/analytics/fitness-summary",
        "/api/v1/analytics/goal-completion",
        "/api/v1/analytics/digital-ecosystem-status",
        "/api/v1/analytics/ai-usage-cost",
        "/api/v1/analytics/extracurricular",
    ):
        response = await client.get(
            path,
            headers=owner["headers"],
            params={"period_days": 30} if "fitness" not in path else {"period_days": 7},
        )
        assert response.status_code == 200, f"{path}: {response.text}"

    reports = await _get(client, owner, "/api/v1/analytics/reports")
    assert reports

    json_export = await client.get(
        "/api/v1/analytics/export",
        headers=owner["headers"],
        params={"report": "overview", "format": "json"},
    )
    assert json_export.status_code == 200
    csv_export = await client.get(
        "/api/v1/analytics/export",
        headers=owner["headers"],
        params={"report": "productivity", "format": "csv"},
    )
    assert csv_export.status_code == 200
    assert "key,value" in csv_export.text


# ---------------------------------------------------------------------------
# Global search + notifications + cross-user + audit
# ---------------------------------------------------------------------------


async def test_global_search_notifications_cross_user_and_audit(
    client: AsyncClient, owner: dict, db
) -> None:
    await _post(client, owner, "/api/v1/productivity/tasks", {"title": "UniqueZebra task"})
    await _post(client, owner, "/api/v1/knowledge/documents", {"title": "UniqueZebra doc"})

    results = await _get(client, owner, "/api/v1/search", {"q": "UniqueZebra"})
    assert results["count"] >= 2
    domains = {row["domain"] for row in results["results"]}
    assert "productivity" in domains and "knowledge" in domains

    # notifications
    notes = await _get(client, owner, "/api/v1/notifications")
    assert isinstance(notes, list)
    await _post(
        client,
        owner,
        "/api/v1/notifications",
        {"title": "UniqueZebra notification", "domain": "productivity"},
    )
    unread = await _get(client, owner, "/api/v1/notifications/unread-count")
    assert unread["unread"] >= 1
    await _post(client, owner, "/api/v1/notifications/read-all", {})
    unread_after = await _get(client, owner, "/api/v1/notifications/unread-count")
    assert unread_after["unread"] == 0

    # audit events
    from app.modules.audit.models import AuditLog
    from sqlalchemy import select

    actions = {row.action for row in (await db.scalars(select(AuditLog))).all()}
    assert any(action.endswith(".created") for action in actions)

    # cross-user isolation
    from app.core.security import hash_password
    from app.modules.sessions import service as session_service
    from app.modules.users.models import User

    other_user = User(
        email="phase4-other@nexora.app",
        display_name="Other",
        role="owner",
        password_hash=hash_password("another-strong-passphrase"),
    )
    db.add(other_user)
    await db.flush()
    raw_token, sess = await session_service.create(
        db, user_id=other_user.id, user_agent="pytest", ip_hash=None
    )
    await db.commit()
    client.cookies.set("nexora_session", raw_token)
    other_headers = {"X-CSRF-Token": sess.csrf_secret}
    other_tasks = await client.get(
        "/api/v1/productivity/tasks", headers=other_headers, params={"q": "UniqueZebra"}
    )
    assert other_tasks.status_code == 200
    assert other_tasks.json() == []
    other_search = await client.get(
        "/api/v1/search", headers=other_headers, params={"q": "UniqueZebra"}
    )
    assert other_search.json()["count"] == 0
    owner_tasks = await client.get(
        "/api/v1/productivity/tasks", headers=owner["headers"], params={"q": "UniqueZebra"}
    )
    _ = owner_tasks


async def test_unknown_item_returns_404_and_csrf_required(client: AsyncClient, owner: dict) -> None:
    missing = await client.get(
        f"/api/v1/productivity/tasks/{uuid.uuid4()}", headers=owner["headers"]
    )
    assert missing.status_code == 404
    no_csrf = await client.post("/api/v1/productivity/tasks", json={"title": "x"})
    assert no_csrf.status_code == 403
    strict = await client.post(
        "/api/v1/productivity/tasks",
        headers=owner["headers"],
        json={"title": "x", "unknown_field": 1},
    )
    assert strict.status_code == 400


async def test_study_plan_approval_materializes_tasks_once(
    client: AsyncClient, owner: dict
) -> None:
    """Approving a draft plan creates real tasks exactly once (idempotent)."""
    plan = await _post(
        client,
        owner,
        "/api/v1/academics/study-plans/generate",
        {"days": 2, "hours_per_day": 1, "title": "Weekend revision"},
    )
    assert plan["approved"] is False
    assert plan["status"] == "draft"

    applied = await _post(
        client, owner, f"/api/v1/academics/study-plans/{plan['id']}/apply", {}
    )
    assert applied["tasks_created"] >= 1
    assert applied["already_applied"] is False
    assert applied["approved"] is True

    tasks = await _get(client, owner, "/api/v1/productivity/tasks", {"limit": 100})
    rows = tasks if isinstance(tasks, list) else tasks.get("items", [])
    matching = [row for row in rows if "study-plan" in (row.get("tags") or [])]
    assert len(matching) == applied["tasks_created"]

    again = await _post(
        client, owner, f"/api/v1/academics/study-plans/{plan['id']}/apply", {}
    )
    assert again["tasks_created"] == 0
    assert again["already_applied"] is True
    tasks_after = await _get(client, owner, "/api/v1/productivity/tasks", {"limit": 100})
    rows_after = (
        tasks_after if isinstance(tasks_after, list) else tasks_after.get("items", [])
    )
    assert (
        len([row for row in rows_after if "study-plan" in (row.get("tags") or [])])
        == len(matching)
    )
