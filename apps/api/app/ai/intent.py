"""Deterministic intent and mode resolution.

The model never decides the operating mode, and a small set of commands never
need a model at all. Everything else is a conversational turn handled by the
planner.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.authz import OperatingMode


@dataclass(frozen=True, slots=True)
class IntentDecision:
    intent: str
    mode: OperatingMode
    direct_tool: str | None = None
    command: str | None = None


DIRECT_COMMANDS: dict[str, tuple[str, str]] = {
    "/health": ("system_health", "system.health"),
    "/preferences": ("preferences", "settings.get"),
}


def resolve(message: str, *, mode: OperatingMode) -> IntentDecision:
    text = message.strip()
    if text:
        command = text.split(maxsplit=1)[0].lower()
        if command in DIRECT_COMMANDS:
            intent, tool = DIRECT_COMMANDS[command]
            return IntentDecision(intent=intent, mode=mode, direct_tool=tool, command=command)
    return IntentDecision(intent="chat", mode=mode)


# ---------------------------------------------------------------------------
# Cross-domain identification (Phase 4 + 5): hint for planning, never a
# permission grant. The planner still chooses tools; the registry still
# enforces permissions + approvals.
# ---------------------------------------------------------------------------

DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "personal": (
        "profile",
        "personal",
        "note",
        "birthday",
        "important date",
        "life event",
        "activity",
        "record",
    ),
    "productivity": (
        "task",
        "todo",
        "reminder",
        "habit",
        "deadline",
        "project plan",
        "weekly plan",
        "daily plan",
        "subtask",
        "overdue",
        "upcoming",
        "productivity",
    ),
    "academics": (
        "course",
        "class",
        "exam",
        "assignment",
        "study",
        "syllabus",
        "chapter",
        "topic",
        "lecture",
        "school",
        "university",
        "academic",
        "revision",
        "result",
        "grade",
    ),
    "skills": (
        "skill",
        "learning",
        "tutorial",
        "certification",
        "roadmap",
        "practice",
        "assessment",
        "course resource",
    ),
    "career": (
        "career",
        "resume",
        "cv",
        "job",
        "interview",
        "application",
        "company",
        "hiring",
        "portfolio",
        "networking",
    ),
    "projects": (
        "project",
        "repository",
        "repo",
        "milestone",
        "issue",
        "branch",
        "release",
        "deployment",
        "commit",
        "github",
    ),
    "health": (
        "health",
        "fitness",
        "exercise",
        "workout",
        "sleep",
        "nutrition",
        "water",
        "wellness",
        "calories",
        "steps",
    ),
    "relationships": (
        "contact",
        "relationship",
        "friend",
        "family",
        "birthday",
        "commitment",
        "personal commitment",
    ),
    "finance": (
        "money",
        "budget",
        "expense",
        "income",
        "savings",
        "finance",
        "spending",
        "recurring",
        "monthly summary",
    ),
    "extracurricular": (
        "club",
        "volunteer",
        "competition",
        "debate",
        "organization",
        "extracurricular",
        "achievement",
        "participation",
    ),
    "goals": (
        "goal",
        "milestone",
        "life plan",
        "strategic plan",
        "short-term",
        "long-term",
        "progress review",
    ),
    "knowledge": (
        "document",
        "knowledge",
        "file",
        "note",
        "reference",
        "tag",
        "version",
        "source",
        "expire",
    ),
    "digital_life": (
        "device",
        "app",
        "software",
        "account",
        "cloud",
        "domain",
        "website",
        "server",
        "subscription",
        "renewal",
    ),
    "ai_automation": (
        "agent",
        "automation",
        "workflow",
        "schedule",
        "tool",
        "approval",
        "usage",
        "cost",
        "integration",
    ),
    "analytics": (
        "analytics",
        "report",
        "statistics",
        "summary",
        "chart",
        "progress report",
        "export",
    ),
    "integrations": (
        "calendar",
        "gmail",
        "email",
        "drive",
        "github",
        "linkedin",
        "cloudflare",
        "aws",
        "vercel",
        "telegram",
        "sync",
        "oauth",
    ),
    "computer": (
        "file",
        "folder",
        "terminal",
        "command",
        "browser",
        "app",
        "docker",
        "git",
        "computer",
        "process",
        "schedule",
    ),
    "workflows": ("workflow", "automation", "schedule", "recurring", "reminder", "event trigger"),
}

_CROSS_DOMAIN_TRIGGERS = ("prepare my week", "prepare my week.", "plan my week", "plan my week.")


def detect_domains(message: str) -> list[str]:
    """Return likely domains for planning hints. Empty list = no hint."""
    text = (message or "").lower()
    if any(trigger in text for trigger in _CROSS_DOMAIN_TRIGGERS):
        return ["academics", "projects", "productivity", "integrations", "workflows"]
    matched: list[str] = []
    for domain, keywords in DOMAIN_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            matched.append(domain)
    return matched[:6]
