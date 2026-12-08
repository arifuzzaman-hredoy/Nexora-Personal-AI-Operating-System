# NEXORA — Agent Architecture

**Status:** Proposed · **Version:** 0.1.0

---

## 1. The core decision: 20 capabilities, 1 runtime

The brief lists 20 specialized agents. Implementing 20 independent LLM loops would produce 20 inconsistent prompt styles, 20 permission models, 20 failure modes, and an unaffordable token bill.

NEXORA instead implements **one orchestrator + 20 declarative capability packs**. A "pack" is data, not a process:

```yaml
# app/agents/packs/academic.yaml  (illustrative; loaded into DB at seed time)
id: academic
display_name: Academic Agent
mission: Track coursework, study progress, exams and academic performance.
tools:
  - academic.list_subjects          # L0 observe
  - academic.get_syllabus           # L0
  - academic.analyze_weakness       # L1 analyze
  - academic.plan_study_schedule    # L2 plan (produces proposals)
  - academic.log_study_session      # L3 execute approved
data_scopes: [academic, memory.read.public]
model_tier: standard
prompt_ref: prompts/academic.md
escalation: [reporting, productivity]
```

The orchestrator loads packs from the DB, so a pack can be edited, versioned, or disabled without a deploy. The LLM only ever sees the **tool subset** for the selected packs — that is what keeps 20 domains from becoming one giant, confused prompt.

### Why this is still genuinely multi-agent

| Multi-agent property | How NEXORA provides it |
|----------------------|------------------------|
| Specialization | Per-pack system prompt + curated tool subset + data scope |
| Delegation | Orchestrator can spawn a **sub-run** with a different pack and return a typed result |
| Coordination | Deterministic planner resolves cross-domain requests (e.g. exam + calendar + sleep) |
| Isolation | Sub-runs get a scoped token: no tools outside their pack |
| Accountability | Each sub-run is an `agent_runs` row with its own cost and audit trail |

---

## 2. Component diagram

```mermaid
flowchart TB
    CMD["User command / trigger"] --> ROUTER

    subgraph ORCH["Orchestrator"]
        ROUTER["1. Intent + mode resolver<br/>(deterministic rules first)"]
        CTX["2. Context assembler<br/>profile · memory · time · permissions"]
        PLAN["3. Planner<br/>LLM structured output"]
        EXEC["4. Executor<br/>parallel read tools · sequential mutations"]
        VER["5. Verifier<br/>schema + postcondition checks"]
        SYN["6. Synthesizer<br/>answer + citations + proposals"]
    end

    ROUTER --> CTX --> PLAN --> EXEC --> VER --> SYN

    PLAN <-->|"tool schemas"| REG["Tool Registry<br/>JSON Schema · permission level · idempotency"]
    EXEC --> REG
    REG --> MODS["Module services<br/>(15 life domains)"]
    REG --> MEMS["Memory service"]
    REG --> AIGW["AI Gateway"]
    REG --> LOCAL["Local agent bridge<br/>(L3+ only)"]

    SYN --> OUT["Response + approval cards"]
    ORCH --> AUD["Audit log + run trace"]
```

---

## 3. The six stages

> **Phase 3 status:** stages 3.1–3.6 are implemented in `app/ai/orchestrator.py`,
> `app/ai/planning.py`, `app/ai/intent.py`, and `app/ai/tools/`. The current tool
> catalogue is the Phase 3 subset (`system.health`, `settings.get`,
> `settings.update_preferences`, `conversation.rename`); the 20 packs arrive in
> Phases 4–5. Two deviations from this design are deliberate: an invalid plan falls
> back to a chat-only answer (no auto-repair pass), and the context assembler currently
> carries conversation history rather than profile/memory/time sections (those land
> with Phase 4 memory). Everything else matches the descriptions below.

### 3.1 Intent + mode resolver (deterministic first)
Regex/keyword/entity rules handle ~60% of commands without an LLM ("add task …", "log 30 min study …", "what's due today"). This saves cost, cuts latency, and makes common operations testable without a model. Only unmatched input goes to the LLM classifier.

Mode resolution is **policy, not model**: `manual` blocks execution, `assisted` allows L0–L2 and gates L3+, `autonomous` allows L3–L4 within pre-approved boundaries. The model cannot promote its own mode.

### 3.2 Context assembler
Builds a token-budgeted context with explicit sections:

```
[PROFILE]        name, timezone, current phase, top goals      (~150 tok)
[TIME]           now, local date, next 7 days busy blocks      (~100 tok)
[PERMISSIONS]    mode, allowed levels, denied scopes           (~80 tok)
[MEMORY]         top-k hybrid retrieval, each with provenance  (~600 tok)
[MODULE SNAPSHOT] counts and urgent items for active packs     (~300 tok)
[TOOLS]          JSON schemas for selected packs only          (~800 tok)
```

Hard budget per model tier; sections are truncated by priority, never silently dropped without a `context_truncated` flag in the trace.

### 3.3 Planner
Produces a **typed plan** (Pydantic-validated), not free text:

```json
{
  "intent": "plan_week_around_exam",
  "packs": ["academic", "productivity"],
  "steps": [
    {"id": "s1", "tool": "academic.list_exams", "args": {"from": "2026-12-08", "to": "2026-12-20"}, "level": 0},
    {"id": "s2", "tool": "productivity.list_events", "args": {"from": "2026-12-08", "to": "2026-12-20"}, "level": 0},
    {"id": "s3", "tool": "academic.propose_study_schedule", "args": {"exam_id": "$s1[0].id"}, "level": 2, "depends_on": ["s1", "s2"]}
  ],
  "assumptions": ["Exam date taken from user message, not yet confirmed"],
  "confidence": 0.82
}
```

Validation rejects: unknown tools, tools outside the selected packs, args failing JSON Schema, level exceeding the mode, and dependency cycles.

### 3.4 Executor
- Read tools (L0/L1) run **in parallel** with per-tool timeouts (default 10 s).
- Mutating tools (L2+) do **not** execute. They emit `action_proposals`.
- A proposal carries a diff preview, a risk class, an expiry (default 24 h), and a hash of the intended mutation. Approval executes exactly that hash — if the underlying state changed, execution fails closed.
- Retries only for idempotent reads and explicitly-marked idempotent writes.

### 3.5 Verifier
Post-conditions, not vibes:
- Response schema validation.
- Row-count / state assertions for writes (`expected_updated >= 1`).
- Citation check: every factual claim about the user must reference a `memory_id` or a tool result ID, else it is flagged `unsupported_claim`.
- Numeric guard: any number presented as a metric must come from a registered metric definition.

### 3.6 Synthesizer
Produces the user-facing answer with:
- `citations[]` → memory/tool provenance
- `proposals[]` → approval cards
- `warnings[]` → truncation, fallback model, stale data
- `run_id` → link to the full trace

---

## 4. Capability packs (all 20)

| # | Pack | Primary domain | Default max level | Notable tools |
|---|------|----------------|-------------------|---------------|
| 1 | Personal | profile, routine, notes, life history | L3 | `profile.update`, `notes.create`, `routine.suggest` |
| 2 | Productivity | tasks, time, calendar, habits, focus | L3 | `tasks.*`, `calendar.*`, `focus.start`, `habits.log` |
| 3 | Academic | subjects, syllabus, exams, results | L3 | `academic.*`, `study.plan` |
| 4 | Career | goals, CV, applications, interviews | L2 | `career.*`, `resume.render` |
| 5 | Skill Development | inventory, roadmaps, courses | L3 | `skills.*`, `roadmap.next_step` |
| 6 | Project | repos, milestones, issues, deploys | L2 | `projects.*`, `github.read_issues` |
| 7 | Health | exercise, sleep, nutrition, water | L3 | `health.log_*`, `health.trend` |
| 8 | Relationship | contacts, dates, commitments | L2 | `contacts.*`, `events.upcoming` |
| 9 | Financial | income, expenses, budgets | L2 | `finance.record`, `budget.status` (read-only by policy) |
| 10 | Extracurricular | competitions, clubs, achievements | L2 | `activities.*` |
| 11 | Future Planning | long/short goals, milestones | L2 | `goals.*`, `goals.dependency_graph` |
| 12 | Research | web/document research, synthesis | L1 | `web.search`, `docs.ingest`, `research.brief` |
| 13 | Coding | codebase analysis, patch proposals | L2 | `repo.search`, `code.propose_patch` |
| 14 | DevOps | local/remote ops, deploy checks | L2 | `shell.run` (allowlisted), `deploy.status` |
| 15 | Computer Control | screen, mouse, keyboard, apps | L3 | `desktop.*` via local agent |
| 16 | Browser | Playwright navigation, extraction | L2 | `browser.*` via local agent |
| 17 | Knowledge | KB, documents, semantic search | L2 | `kb.search`, `docs.ingest` |
| 18 | Reporting | daily/weekly/monthly/yearly reports | L1 | `reports.generate`, `reports.export` |
| 19 | Automation | schedules, rules, monitors | L3 | `automation.create`, `automation.pause` |
| 20 | Security | authz review, audit inspection, secret hygiene | L1 | `audit.query`, `security.posture` |

**Escalation graph:** each pack declares `escalation` targets. The orchestrator may delegate one level deep; deeper chains are rejected to prevent runaway recursion.

---

## 5. Permission model (enforced in code, not prompts)

| Level | Name | Examples | Gate |
|-------|------|----------|------|
| L0 | Observe | read tasks, read calendar | none |
| L1 | Analyze | compute trends, summarize | none |
| L2 | Plan | propose schedule, draft message | none (output is a proposal) |
| L3 | Execute approved | create task, log study session | approval token |
| L4 | Execute authorized routine | auto-log water, auto-reschedule low-risk | standing grant + boundary |
| L5 | High impact | delete files, send message, spend money, deploy prod, change security | explicit per-action confirmation + re-auth |

Implementation: `ToolSpec.level` is checked in `ToolRegistry.invoke()`, **before** any side effect. The check uses `PermissionContext` (mode + standing grants + action scope). A prompt injection that convinces the model to call `files.delete` still hits the gate — the model has no authority to bypass it.

```python
async def invoke(self, tool: str, args: dict, ctx: PermissionContext):
    spec = self._specs[tool]
    if not ctx.allows(spec.level, spec.scopes):
        raise PermissionDenied(tool, spec.level, ctx.mode)
    if spec.level >= 3:
        assert ctx.approval_token_matches(tool, args)   # hash-bound
    return await self._impl[tool](**args)
```

---

## 6. Failure handling

| Failure | Behavior |
|---------|----------|
| Provider 429/5xx | Exponential backoff (3 tries) → fallback model in chain → degrade to data-only answer with a warning |
| Tool timeout | Step marked `timeout`, plan continues if the step is optional; else partial result + explicit warning |
| Tool exception | Retried once if idempotent; then surfaced as `step_failed`, never swallowed |
| Schema-invalid plan | Rejected by `validate_plan`; the run degrades to a chat-only answer with a `plan_rejected:<code>` warning (no repair pass in v0.1) |
| Approval expired | Proposal becomes `expired`; no execution |
| Budget exceeded | Run halts with `budget_exceeded`; partial results returned |
| Emergency stop | `system_state.autonomy_paused = true`; worker skips all L4 jobs; API rejects L3+ execution |

---

## 7. Prompt and pack governance

- Prompts are versioned files (`app/agents/prompts/*.md`) with a `version` header, hashed into `agent_runs.prompt_hash`.
- Changing a pack requires a passing eval suite (`tests/eval/`) before it is activated.
- Every pack has a golden set of 10–20 scenarios (input → expected tool set / refusal / proposal).
- A pack can be disabled at runtime via settings; the orchestrator then returns `capability_unavailable` instead of guessing.

---

## 8. What the orchestrator will refuse

- Planning with a tool not in the active packs.
- Executing L3+ without a matching approval hash.
- Calling `shell.run` with a command outside the allowlist (default: deny).
- Reading a data scope not granted to the pack.
- Continuing after the per-run cost ceiling is hit.
- Treating a model's assertion as a confirmed personal fact (memory writes are always `unverified` unless the user confirms).

These refusals are covered by tests; they are not prompt suggestions.
