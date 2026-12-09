# Core Intelligence Architecture — Universal AI Routing (Mission #3 Finalization)

**Date:** 2026-12-09
**Scope:** `apps/api/app/ai/intelligence.py`, `apps/api/app/ai/orchestrator.py`

## Problem

NEXORA behaved like a personal-database search interface: every conversational
turn retrieved personal memory and ran LLM tool planning before synthesis, so a
general question such as "What do you know about Bangladesh?" could return
internal "not found" behaviour instead of a general AI answer, and paid the full
retrieval + planning latency on every turn.

## Design: two sources, six categories

The classifier (`classify_intelligence`) is deterministic and makes no LLM call.
It returns a source (`general` | `personal`) and a category
(`general_knowledge`, `programming`, `personal`, `project`, `action`, `mixed`):

| Category | Source | Memory retrieval | Tool planning |
|---|---|---|---|
| `general_knowledge` | general | skipped | skipped (empty plan) |
| `programming` | general | skipped | skipped |
| `personal` | personal | owner-scoped search | enabled |
| `project` | personal | owner-scoped search | enabled |
| `action` | personal | owner-scoped search | enabled (proposals for mutations) |
| `mixed` | personal | owner-scoped search | enabled |

## Hardening rules (Objective A3)

- Word-boundary matching only — naive substrings misfired ("address" contains
  "add", "set theory" read as an action, "add up" read as an action).
- Action intent requires a mutating verb **plus** an imperative/request/object
  context ("change my theme", "please create a task"). Content-generation
  verbs (write/explain/describe) are not actions.
- Code-generation objects ("add a function", "set up Docker") are general
  unless owner data is explicitly referenced ("add a task to my list").
- Explanatory frames ("how does X change Y?", "what is set theory?") are
  knowledge questions, not executions.
- Uncertain owner-scoped cases fail safe to `personal`: retrieval is read-only,
  owner-isolated, and never authorizes anything by itself.

## Orchestrator integration

`personal_context = (source == personal) OR detected_domains OR has_action_intent`.
General-source turns skip `_memory_context` and the planner call entirely and go
straight to synthesis with an empty plan, so general knowledge comes from the
provider's pretrained knowledge. Personal/domain/action turns keep the existing
plan → validate → execute/propose → synthesize pipeline unchanged, including
approval gates for mutating tools, per-call usage/cost ledger entries, and the
free-only provider guard.

## Evidence

- `tests/unit/test_intelligence.py` — parametrized coverage for general,
  programming, personal, project, action, mixed, and false-positive phrasings.
- `tests/integration/test_ai_chat.py` — general turns now record the synthesis
  call only; mutating requests still produce proposals (approval flow intact).
- Stage timings: `memory_retrieval_ms` and `plan_ms` are logged per run so the
  retrieval/planning share of latency is measurable (see
  `docs/PERFORMANCE_OPTIMIZATION_REPORT.md`).

## Limitations

- Classification is heuristic (deterministic rules, no learned model). Exotic
  phrasings can misclassify; the failure mode is bounded: misclassifying toward
  `personal` costs latency but not security, misclassifying toward `general`
  loses personalization for that turn but never leaks data.
- Knowledge-base document search is not a separate router source; retrieved
  memory/documents remain untrusted context inside the existing pipeline.
