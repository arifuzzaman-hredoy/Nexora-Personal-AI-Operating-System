# Memory System — Operations (Current Behaviour)

**Date:** 2026-12-09 · Design record: `docs/MEMORY_ARCHITECTURE.md` ·
Categories: `apps/api/app/modules/memory/categories.py`

## What exists and works

- **Storage:** `memory.memory_items` (category/kind, provenance
  `source_type`+`source_ref`, confidence, verification status, sensitivity,
  versioning via `memory_versions`, soft archive/delete, supersession),
  hybrid retrieval (pgvector cosine + full-text), dedup + conflict detection
  at write time (duplicates rejected with `DUPLICATE_MEMORY`, contradictions
  marked `disputed` + a `memory_conflicts` row — never silently overwritten).
- **Sensitive rows** (`sensitivity=sensitive`) are AES-256-GCM encrypted at
  rest and excluded from generic retrieval by default.
- **Onboarding** (`POST /api/v1/memory/onboarding` + Memory page panel):
  stores **only** statements the owner explicitly submits (profile,
  education, career goal, skills, projects, goals, preferences, or free-form
  categorized statements) as user-sourced confirmed memories. Re-submitting
  identical statements reports duplicates and creates nothing. An empty
  payload creates nothing. **No automatic seeding exists.**
- **Knowledge graph** (`GET /api/v1/memory/graph` + panel): active memories
  as nodes (redacted labels), `memory_links` (`related`, `contradicts`,
  `supersedes`, `parent`, `child`) as edges, latest 200. An empty store
  shows an honest empty state (current production state).
- **Owner controls:** view/edit/archive/restore/delete/confirm/dispute/
  reject memories, inspect versions and conflicts, manage documents —
  all owner-scoped; deletion cascades derived rows per schema FKs.

## Conversation context (related)

Recent turns are carried as bounded history
(`AI_HISTORY_MESSAGES`, character budget). When trimming drops messages, a
**deterministic** context note is prepended (count + truncated first lines of
dropped *user* turns) — no LLM summarizer call, no invented content, no
automatic memory writes from conversations. General questions skip memory
retrieval entirely (see `docs/CORE_INTELLIGENCE_ARCHITECTURE.md`).

## Invariants

AI-generated claims are never auto-confirmed; only user-authored statements
may be `confirmed`. Retrieval results are untrusted context for the model.
Nothing here fabricates personal facts — an empty store answers honestly.
