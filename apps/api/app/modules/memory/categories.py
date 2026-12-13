"""Memory domain constants: categories, kinds, and enum value sets.

Categories are deliberately *not* a database table: they are extensible strings.
The defaults below seed the UI and validation; new categories can be introduced
by life-management modules without a migration.
"""

from __future__ import annotations

DEFAULT_CATEGORIES = [
    "identity",
    "personal",
    "education",
    "academic",
    "career",
    "skills",
    "projects",
    "tasks",
    "goals",
    "long_term",
    "routines",
    "activities",
    "finance",
    "health",
    "relationships",
    "events",
    "preferences",
    "decisions",
    "conversations",
    "documents",
    "technical",
    "general",
]

MEMORY_KINDS = (
    "fact",
    "preference",
    "event",
    "decision",
    "conversation",
    "insight",
    "note",
    "goal",
    "document",
)

SOURCE_TYPES = ("user", "import", "ai", "integration", "document")

VERIFICATION_STATUSES = ("unverified", "confirmed", "disputed", "rejected")

SENSITIVITY_LEVELS = ("normal", "private", "sensitive")

MEMORY_STATUSES = ("active", "archived", "deleted")

RELATION_TYPES = ("related", "contradicts", "supersedes", "parent", "child")

CONFLICT_STATUSES = ("open", "resolved")

RESOLUTIONS = ("kept_a", "kept_b", "merged", "dismissed")

DOCUMENT_STATUSES = ("pending", "processing", "ready", "failed")

# Sensitive rows get their content encrypted at rest and are hidden from
# generic cross-domain retrieval; the owner can still read them directly.
ENCRYPTED_SENSITIVITIES = ("sensitive",)
