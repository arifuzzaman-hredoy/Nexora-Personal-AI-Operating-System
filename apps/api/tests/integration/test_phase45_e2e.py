"""Realistic end-to-end across memory, academic, productivity, projects,
integrations, orchestrator, approval, computer control, execution verification."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from app.ai.tools.base import ToolContext
from app.ai.tools.registry import tool_registry
from app.core.authz import OperatingMode
from app.core.config import get_settings
from app.modules.ai import execution
from app.modules.life.models import Assignment, Exam, Project, ProjectMilestone, Task
from app.modules.memory.service import MemoryService
from app.modules.users.service import get_by_email
from sqlalchemy import func, select


async def test_cross_domain_prepare_week_approval_computer_workflow_e2e(
    db, owner: dict, tmp_path, monkeypatch
) -> None:
    user = await get_by_email(db, "owner@nexora.app")
    assert user is not None
    settings = get_settings()

    # Computer-control allowlisted root for this test.
    monkeypatch.setenv("NEXORA_COMPUTER_ALLOWED_DIRECTORIES", str(tmp_path))
    from app.core.config import get_settings as _gs

    _gs.cache_clear()
    settings = _gs()

    # ---- Memory -----------------------------------------------------------
    memory = MemoryService(db, user=user, settings=settings)
    memory_item = await memory.create(
        category="academic",
        content="Final exam covers chapters 1-5; weak topic is joins",
        kind="note",
        source_type="user",
    )
    assert memory_item.verification_status == "confirmed"

    # ---- Cross-domain records --------------------------------------------
    now = datetime.now(memory_item.created_at.tzinfo)
    exam = Exam(user_id=user.id, title="Database final", exam_date=now + timedelta(days=4))
    assignment = Assignment(user_id=user.id, title="SQL project", deadline=now + timedelta(days=3))
    project = Project(
        user_id=user.id, name="NEXORA", progress=50, target_date=(now + timedelta(days=5)).date()
    )
    db.add(exam)
    db.add(assignment)
    db.add(project)
    await db.flush()
    milestone = ProjectMilestone(
        user_id=user.id,
        project_id=project.id,
        title="Phase 4 ship",
        target_date=(now + timedelta(days=2)).date(),
    )
    db.add(milestone)
    await db.flush()

    # Integration framework presence (mock; no live verification).
    from app.modules.integrations.service import providers_catalog

    catalog = await providers_catalog(db, user_id=user.id)
    assert {p["name"] for p in catalog} >= {"github", "google_calendar", "telegram"}

    await db.commit()

    ctx = ToolContext(
        db=db, user=user, app_settings=settings, mode=OperatingMode.MANUAL, autonomy_paused=False
    )
    await tool_registry.sync_catalog(db)
    await db.commit()

    # ---- Orchestrator capability + cross-domain planning ------------------
    outcome = await tool_registry.invoke(ctx, "life.prepare_week", {"days": 7})
    assert outcome.status == "ok", outcome
    assert outcome.result is not None
    assert outcome.result["academic_deadlines"]["exams"]
    assert outcome.result["academic_deadlines"]["assignments"]
    assert outcome.result["project_deadlines"]["milestones"]
    assert outcome.result["approval_required_to_execute"] is True

    # ---- Approval-gated productivity execution ----------------------------
    task_title = "Review joins before final + ship phase 4"
    denied = await tool_registry.invoke(ctx, "productivity.create_task", {"title": task_title})
    assert denied.status == "denied" and denied.error_code == "APPROVAL_REQUIRED"

    spec = tool_registry.get("productivity.create_task")
    assert spec is not None
    proposal = await execution.create_proposal(
        db,
        user_id=user.id,
        run_id=None,
        conversation_id=None,
        spec=spec,
        args={"title": task_title},
        ttl_hours=1,
    )
    await db.commit()
    await execution.approve(db, user_id=user.id, proposal_id=proposal.id, reauth_used=True)
    proposal = await execution.get_owned(db, user_id=user.id, proposal_id=proposal.id, lock=True)
    proposal = await execution.execute_approved(db, ctx=ctx, proposal=proposal)
    await db.commit()
    assert proposal.status == "executed"

    created_task = await db.scalar(
        select(Task).where(Task.user_id == user.id, Task.title == task_title)
    )
    assert created_task is not None

    # ---- Computer control: approval-gated file creation + verification ----
    workspace = Path(tmp_path) / "nexora-e2e"
    workspace.mkdir(parents=True, exist_ok=True)
    target_file = workspace / "week-plan.md"
    content = "# Weekly plan\n\n- Review joins\n- Ship phase 4\n"

    fs_denied = await tool_registry.invoke(
        ctx, "fs.create_file", {"path": str(target_file), "content": content}
    )
    assert fs_denied.status == "denied"

    fs_spec = tool_registry.get("fs.create_file")
    assert fs_spec is not None
    fs_proposal = await execution.create_proposal(
        db,
        user_id=user.id,
        run_id=None,
        conversation_id=None,
        spec=fs_spec,
        args={"path": str(target_file), "content": content},
        ttl_hours=1,
    )
    await db.commit()
    await execution.approve(db, user_id=user.id, proposal_id=fs_proposal.id, reauth_used=True)
    fs_proposal = await execution.get_owned(
        db, user_id=user.id, proposal_id=fs_proposal.id, lock=True
    )
    fs_proposal = await execution.execute_approved(db, ctx=ctx, proposal=fs_proposal)
    await db.commit()
    assert fs_proposal.status == "executed", fs_proposal.error_code
    assert target_file.exists()
    assert "Review joins" in target_file.read_text(encoding="utf-8")

    # read back through registry verification
    read_back = await tool_registry.invoke(ctx, "fs.read", {"path": str(target_file)})
    assert read_back.status == "ok"
    assert read_back.result and "Review joins" in read_back.result["content"]

    # ---- Workflow execution + verification --------------------------------
    from app.modules.workflows.service import run_template

    workflow_result = await run_template(
        db,
        user=user,
        name="repo_health_check",
        input={"working_directory": str(tmp_path)},
        settings=settings,
        trigger="e2e",
    )
    assert workflow_result["status"] in {
        "completed",
        "failed",
    }  # repo_health_check tolerates failures
    steps = {step["step_id"]: step for step in workflow_result["steps"]}
    assert steps["git_status"]["status"] in {"completed", "failed", "skipped"}
    assert steps["tests"]["status"] in {"completed", "failed", "skipped"}

    # ---- Notifications + audit + analytics + memory verification ----------
    from app.modules.audit.models import AuditLog
    from app.modules.notifications.models import Notification

    notifications = int(
        await db.scalar(
            select(func.count()).select_from(Notification).where(Notification.user_id == user.id)
        )
        or 0
    )
    assert notifications >= 1
    actions = {row.action for row in (await db.scalars(select(AuditLog))).all()}
    assert "ai.proposal.approved" in actions
    assert "tool.invoke" in actions
    assert (
        "workflow.execution.started" in actions
        or "workflow.execution.completed" in actions
        or "workflow.execution.failed" in actions
    )

    analytics = await tool_registry.invoke(ctx, "analytics.overview", {})
    assert analytics.status == "ok"
    knowledge = await tool_registry.invoke(ctx, "knowledge.search", {"query": "joins", "limit": 5})
    assert knowledge.status == "ok"
    refreshed_memory = await memory.get(memory_item.id)
    assert refreshed_memory.verification_status == "confirmed"  # not reset
