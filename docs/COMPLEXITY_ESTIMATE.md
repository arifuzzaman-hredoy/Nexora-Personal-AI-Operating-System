# NEXORA — Development Complexity Estimate

**Purpose:** an honest sizing of the work, not a sales pitch.

---

## 1. Method

Each unit is sized by: schema + service + API + UI + tests + docs. Estimates assume one experienced developer working ~20 h/week with AI assistance, and include review/debug time (typically 30–40% of build time).

**Unit sizes:** S = 0.5–1 day · M = 2–3 days · L = 4–6 days · XL = 8–12 days.

---

## 2. By phase

| Phase | Work units | Estimate | Confidence |
|-------|-----------|----------|-----------|
| 0 Audit | 1 (done) | 0.5 day | high |
| 1 Blueprint | 1 (done) | 2 days | high |
| 2 Core infra | 14 units (app factory, config, DB, migrations, auth, sessions, CSRF, rate limit, logging, errors, audit, health, Docker, web shell, tests) | **3–4 weeks** | medium-high |
| 3 AI brain | 12 units (gateway, 3 adapters, registry, cost, orchestrator ×6 stages, tool registry, SSE, traces, approvals, tests) | **3–4 weeks** | medium |
| 4 Memory | 10 units (schema, write pipeline, dedupe, embeddings, hybrid search, scopes, versions, ingestion, export, eval) | **3 weeks** | medium |
| 5 Life modules | 15 modules × ~3 units = 45 units | **8–12 weeks** | medium |
| 6 Computer control | 10 units (agent skeleton, pairing, WSS, signing, screenshot, input, windows, files, shell, playwright) | **3–4 weeks** | medium-low (OS quirks) |
| 7 Integrations | 6 integrations × ~2 units | **3–4 weeks** | medium-low (external APIs) |
| 8 Autonomy | 8 units (scheduler, worker, monitors, brief, approvals UI, notifications, budgets, stop) | **3 weeks** | medium |
| 9 Interfaces | PWA 2 wks, desktop 3 wks, Telegram 1.5 wks, voice 3 wks | **6–10 weeks** | low (voice is research-y) |
| 10 Hardening | 8 units (security matrix, perf, backup drill, monitoring, docs, deploy verification) | **3–4 weeks** | medium |

**Total:** ~38–55 weeks of part-time work → **9–14 months** for the full vision.

---

## 3. MVP boundary (what is realistic first)

| Included | Weeks |
|----------|-------|
| Phase 2 (infra + auth + dashboard shell) | 4 |
| Phase 3 (AI chat + tools + approvals) | 4 |
| Phase 4 (memory + documents) | 3 |
| Productivity module | 1.5 |
| Academic module | 1.5 |
| Goals + daily brief | 1 |
| **MVP total** | **~15 weeks part-time / ~6 weeks full-time** |

The MVP already delivers the core promise: one interface, real memory, real tool use with approvals, and a daily brief.

---

## 4. Complexity hotspots (ranked)

| Rank | Area | Why it's hard | De-risk by |
|------|------|---------------|-----------|
| 1 | Agent orchestration reliability | LLMs produce invalid plans; partial failures are the norm | Typed plans, schema repair, deterministic fallback, extensive fakes |
| 2 | Memory correctness | Dedupe/contradiction/provenance have fuzzy edges | Golden-set eval, conservative defaults, human confirmation |
| 3 | Windows automation | DPI, focus, timing, app-specific quirks | Prefer APIs, capability flags, explicit unsupported errors |
| 4 | Security of local control | Highest blast radius in the system | Signed per-action tokens, path jail, allowlists, tests |
| 5 | Reporting semantics | Easy to produce misleading metrics | Formula registry + hand-computed fixtures |
| 6 | Frontend state at scale | 15 domains × filters × caching | React Query + generated types + consistent list/detail patterns |
| 7 | Cost control | Loops can burn money | Hard ceilings, cheap default tier, usage dashboard |

---

## 5. What makes it *less* complex than it looks

- **One user.** No tenancy, no orgs, no billing, no per-seat permissions.
- **One database.** No distributed transactions, no eventual consistency.
- **One deployment target** for v0.1 (local Compose).
- **Uniform module contract** — after the 3rd module, the rest are largely repetitive.
- **Deterministic-first design** — most commands never touch an LLM.
- **20 packs are data**, not 20 codebases.

## 6. What makes it *more* complex than it looks

- Every module needs *real* UI states (empty, loading, error, conflict), not just CRUD endpoints.
- Memory quality is a research-flavored problem; the eval harness is not optional.
- Security must be built in from the first commit; retrofitting authz is expensive.
- Cross-domain queries (exam + calendar + sleep + budget) require careful context budgeting.
- Documentation and verification are ~20% of total effort, and they are required here.

---

## 7. Delivery confidence

| Scope | Confidence it ships | Condition |
|-------|---------------------|-----------|
| Phase 2 | 95% | Docker or local Postgres available |
| Phase 3 | 85% | One LLM key provided |
| Phase 4 | 80% | Eval harness accepted as a gate |
| MVP (2–4 + 3 modules) | 75% | Scope freeze respected |
| Full 15 modules | 60% | Sustained effort over months |
| All 5 interfaces | 40% | Voice is genuinely uncertain |

These are engineering estimates, not commitments. They will be revised after Phase 2 with real velocity data.
