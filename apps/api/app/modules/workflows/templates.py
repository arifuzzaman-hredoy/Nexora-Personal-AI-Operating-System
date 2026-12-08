# mypy: ignore-errors
"""Built-in workflow templates (mutating steps always require approval)."""

from __future__ import annotations

from typing import Any

VALID_TEMPLATES: list[dict[str, Any]] = [
    {
        "name": "repo_health_check",
        "title": "Inspect repo + run tests + report (read-only + test execution)",
        "steps": [
            {
                "id": "git_status",
                "type": "tool",
                "tool": "dev.git_status",
                "args": {"working_directory": "$input.working_directory"},
            },
            {
                "id": "git_branch",
                "type": "tool",
                "tool": "dev.git_branch",
                "args": {"working_directory": "$input.working_directory"},
                "depends_on": ["git_status"],
            },
            {
                "id": "commit_summary",
                "type": "tool",
                "tool": "dev.git_commit_summary",
                "args": {"working_directory": "$input.working_directory", "limit": 10},
                "depends_on": ["git_status"],
            },
            {
                "id": "tests",
                "type": "tool",
                "tool": "dev.test",
                "args": {"working_directory": "$input.working_directory"},
                "depends_on": ["git_status"],
                "on_failure": "continue",
            },
            {
                "id": "diff_summary",
                "type": "tool",
                "tool": "dev.git_diff_summary",
                "args": {"working_directory": "$input.working_directory"},
                "depends_on": ["tests"],
                "on_failure": "continue",
            },
        ],
    },
    {
        "name": "repo_fix_with_approval",
        "title": "Inspect repo → identify failing tests → propose change → approval → apply → test → report",  # noqa: E501
        "steps": [
            {
                "id": "git_status",
                "type": "tool",
                "tool": "dev.git_status",
                "args": {"working_directory": "$input.working_directory"},
            },
            {
                "id": "tests",
                "type": "tool",
                "tool": "dev.test",
                "args": {"working_directory": "$input.working_directory"},
                "depends_on": ["git_status"],
                "on_failure": "continue",
            },
            {
                "id": "analyze",
                "type": "tool",
                "tool": "dev.git_diff_summary",
                "args": {"working_directory": "$input.working_directory"},
                "depends_on": ["tests"],
                "on_failure": "continue",
            },
            {
                "id": "propose_changes",
                "type": "approval",
                "message": "Review test output + proposed changes; approve to apply.",
                "depends_on": ["analyze"],
            },
            {
                "id": "apply_changes",
                "type": "tool",
                "tool": "fs.edit_file",
                "args": {"path": "$input.target_file", "new_content": "$input.proposed_content"},
                "depends_on": ["propose_changes"],
            },
            {
                "id": "tests_after",
                "type": "tool",
                "tool": "dev.test",
                "args": {"working_directory": "$input.working_directory"},
                "depends_on": ["apply_changes"],
                "on_failure": "continue",
            },
            {
                "id": "report",
                "type": "tool",
                "tool": "dev.git_diff_summary",
                "args": {"working_directory": "$input.working_directory"},
                "depends_on": ["tests_after"],
                "on_failure": "continue",
            },
        ],
    },
    {
        "name": "academic_weekly_study_plan",
        "title": "Academic deadlines + tasks + schedule → proposed weekly study plan → approval → add tasks",  # noqa: E501
        "steps": [
            {
                "id": "academic_deadlines",
                "type": "tool",
                "tool": "academics.list_exams",
                "args": {"days": 7},
            },
            {"id": "assignments", "type": "tool", "tool": "academics.list_assignments", "args": {}},
            {
                "id": "existing_tasks",
                "type": "tool",
                "tool": "productivity.list_tasks",
                "args": {"limit": 30},
            },
            {
                "id": "schedule_context",
                "type": "tool",
                "tool": "life.prepare_week",
                "args": {"days": 7},
                "depends_on": ["academic_deadlines", "assignments", "existing_tasks"],
            },
            {
                "id": "present_plan",
                "type": "approval",
                "message": "Review proposed weekly study plan; approve tasks to add.",
                "depends_on": ["schedule_context"],
            },
            {
                "id": "add_approved_tasks",
                "type": "tool",
                "tool": "productivity.create_task",
                "args": {
                    "title": "$input.task_title",
                    "deadline": "$input.task_deadline",
                    "source": "academic_weekly_study_plan",
                },
                "depends_on": ["present_plan"],
            },
        ],
    },
    {
        "name": "prepare_week",
        "title": "Prepare my week across academics, projects, tasks, calendar, conflicts",
        "steps": [
            {"id": "gather", "type": "tool", "tool": "life.prepare_week", "args": {"days": 7}},
            {
                "id": "approve",
                "type": "approval",
                "message": "Review proposed schedule + conflicts; approve scheduling operations.",
                "depends_on": ["gather"],
            },
            {
                "id": "add_task",
                "type": "tool",
                "tool": "productivity.create_task",
                "args": {
                    "title": "$input.task_title",
                    "deadline": "$input.task_deadline",
                    "source": "prepare_week",
                },
                "depends_on": ["approve"],
            },
        ],
    },
    {
        "name": "deadline_reminders",
        "title": "Scan upcoming + overdue + incomplete + conflicts → actionable suggestions",
        "steps": [
            {"id": "scan", "type": "tool", "tool": "proactive.scan", "args": {}},
        ],
    },
    {
        "name": "project_monitoring",
        "title": "Monitor recorded projects + repository status + overdue",
        "steps": [
            {"id": "projects", "type": "tool", "tool": "projects.list", "args": {}},
            {
                "id": "overdue",
                "type": "tool",
                "tool": "projects.overdue",
                "args": {},
                "depends_on": ["projects"],
            },
            {
                "id": "git",
                "type": "tool",
                "tool": "dev.git_status",
                "args": {"working_directory": "$input.working_directory"},
                "depends_on": ["projects"],
                "on_failure": "continue",
            },
        ],
    },
    {
        "name": "integration_synchronization",
        "title": "Confirm + read-only sync of connected integrations + health check",
        "steps": [
            {
                "id": "confirm",
                "type": "approval",
                "message": "Confirm read-only sync of connected integrations.",
            },
        ],
    },
]


def list_templates() -> list[dict[str, Any]]:
    return [
        {
            "name": template["name"],
            "title": template.get("title", template["name"]),
            "steps": len(template["steps"]),
        }
        for template in VALID_TEMPLATES
    ]


def get_template(name: str) -> dict[str, Any] | None:
    for template in VALID_TEMPLATES:
        if template["name"] == name:
            return template
    return None
