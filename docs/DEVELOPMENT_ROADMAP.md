# NEXORA — Development Roadmap

**Status:** Phases 0–3 complete; Phase 4 next. Phase 3 exit criteria were verified on 2026-12-08 (see `IMPLEMENTATION_STATUS.md`).
**Estimation basis:** one developer, part-time (~20 h/week), production-quality bar, no pre-built scaffolding.

---

## 1. Phase map

| Phase | Name | Deliverable | Exit criteria | Est. effort |
|-------|------|-------------|---------------|-------------|
| 0 | Environment audit | `docs/ENVIRONMENT_AUDIT.md` | Machine constraints documented, blockers identified | ✅ done |
| 1 | System blueprint | 12+ design docs | Docs consistent, ADRs recorded, structure agreed | ✅ done |
| 2 | Core infrastructure | Runnable API + web + DB + auth | `docker compose up` works; login works; tests green | ✅ done |
| 3 | Master AI brain | AI gateway + orchestrator + tools | Chat streams; tools callable; cost tracked; fallback works; approvals enforced | ✅ done |
| 4 | Central memory | Memory + documents + retrieval | Provenance enforced; eval precision@5 ≥ 0.85 | 3 weeks |
| 5 | Life management | 15 modules, incrementally | Each module: CRUD + tests + UI + docs | 8–12 weeks |
| 6 | Computer control | Local agent | 8 capabilities, signed actions, path jail, tests | 3–4 weeks |
| 7 | Integrations | GitHub, calendar, Telegram, cloud read-only | Live-verified calls recorded | 3–4 weeks |
| 8 | Autonomous execution | Scheduler, monitors, approvals, briefs | Approval workflow end-to-end; monitors fire correctly | 3 weeks |
| 9 | Interfaces | Desktop, mobile/PWA, Telegram, voice | Same backend, shared contracts | 6–10 weeks |
| 10 | Production hardening | Security/perf/backup/monitoring | Security acceptance criteria all pass | 3–4 weeks |

**Total:** ~9–14 months at 20 h/week for the full vision. The MVP (Phases 2–4 + core modules) is ~10–12 weeks.

---

## 2. Phase 2 — Core infrastructure (next)

### Deliverables
```
apps/api/
  app/main.py                 FastAPI app factory, lifespan, middleware
  app/core/config.py          pydantic-settings, fail-fast validation
  app/core/db.py              async engine, session, transaction helper
  app/core/logging.py         structlog JSON, redaction processor
  app/core/errors.py          error registry + handlers
  app/core/security.py        argon2, tokens, csrf, crypto (AES-GCM)
  app/api/v1/auth.py          login/logout/session/reauth
  app/api/v1/system.py        health/info
  app/modules/users/…         models, service, repository
  app/modules/audit/…         append-only log + hash chain
  alembic/versions/0001_initial.py
  tests/…                     unit + integration
apps/web/
  app/(auth)/login/page.tsx
  app/(app)/dashboard/page.tsx
  app/(app)/settings/page.tsx
  lib/api.ts                  typed client from OpenAPI
  components/ui/…             button, input, card, table, dialog
docker-compose.yml
.env.example
scripts/dev.sh, scripts/migrate.sh
```

### Exit criteria (all must be true, with evidence)
1. `docker compose up -d` starts `db`, `api`, `web`; all healthy.
2. `alembic upgrade head` creates the schema from scratch on an empty DB.
3. Login → cookie → `GET /auth/session` → logout works in a real browser.
4. CSRF rejects a POST without the header (test).
5. Rate limiter blocks the 6th login attempt in a minute (test).
6. `pytest` passes with ≥ 80% coverage on `core/` and `auth`.
7. Structured logs are valid JSON and contain no secret values (grep test).
8. `GET /system/health` reports DB status truthfully (stops DB → 503).
9. Dashboard renders with real data from the API (no mock).
10. `README` quickstart verified from a clean shell.

---

## 3. Phase 3 — Master AI brain  ✅ complete (2026-12-08)

**Scope:** provider protocol + OpenAI/Anthropic/OpenAI-compatible/fake adapters, model registry, token/cost accounting, fallback chain with bounded retries, orchestrator (intent → context → typed plan → tool validation → proposals → execution → verification → synthesis), central tool registry with L0–L5 gating, hash-bound single-use approvals, SSE chat, run traces, usage endpoints.

**Exit criteria met:** streaming chat through the authenticated frontend; read tools execute and are cited; a mutating request creates a proposal that cannot execute without a hash-bound, re-auth approval; tampered/expired/replayed approvals are rejected; cost is recorded in `llm_calls` and `usage_daily`; a forced provider failure degrades to a chat-only answer. Live-key verification (real streamed answer with ≥ 2 tool calls against a real provider) remains blocked on an operator-supplied API key — see `IMPLEMENTATION_STATUS.md`.

---

## 4. Phase 4 — Central memory

**Scope:** `memory_items` + versions + scopes, embeddings, hybrid search, document ingestion (md/txt/pdf), confirm/dispute/export, golden-set eval harness.

**Exit criteria:** precision@5 ≥ 0.85 on the golden set; AI-sourced facts are always `unverified`; health scope invisible to the finance pack (test); export contains provenance and no secrets; 100-doc ingest completes with progress and resumability.

---

## 5. Phase 5 — Life management (incremental order)

Order chosen by dependency and daily value:

1. **Productivity** (tasks, events, time, habits) — everything else references tasks/events.
2. **Academic** (subjects → syllabus → topics → exams → results).
3. **Goals** (short/long, dependencies) — needed by reporting.
4. **Projects** (milestones, issues, links).
5. **Skills** (inventory, roadmaps, courses).
6. **Knowledge** (notes, documents, collections).
7. **Personal** (profile, routine, notes, life history).
8. **Career** (goals, applications, resumes).
9. **Health** (workouts, sleep, nutrition, water, body metrics).
10. **Relationships** (contacts, dates, commitments).
11. **Finance** (accounts, transactions, budgets, subscriptions).
12. **Extracurricular** (activities, achievements, certificates).
13. **Future planning** (life milestones, strategic views).
14. **Reporting** (all periods, metric registry).
15. **Digital life** (device/file/browser surfaces).

**Per-module definition of done:** schema + migration · service + validation · 6+ endpoints · authz tests · UI list/detail/create/edit · empty/error/loading states · audit on mutations · docs section · seed data.

---

## 6. Phase 6 — Computer control

Order: screenshot (L0) → file read (L0) → app launch (L3) → window management (L3) → keyboard/mouse (L3) → shell allowlist (L3) → Playwright browser (L2/L3) → desktop workflows (L4).

**Exit criteria:** pairing flow works; unsigned/expired/out-of-capability actions rejected; path traversal blocked; shell metacharacters blocked; panic hotkey disconnects; every action audited.

---

## 7. Phase 8 — Autonomous execution

- APScheduler with DB-backed job definitions; worker process.
- Monitors: overdue tasks, deadline conflicts, idle projects, habit streaks broken, budget overrun, upcoming dates, subscription renewals.
- Daily brief (data-only path must not call an LLM).
- Approval inbox + notification channels.
- Emergency stop verified end-to-end.

---

## 8. Dependencies between phases

```mermaid
flowchart LR
    P0 --> P1 --> P2 --> P3 --> P4
    P4 --> P5
    P2 --> P6
    P3 --> P8
    P4 --> P8
    P5 --> P8
    P5 --> P7
    P6 --> P7
    P8 --> P9
    P5 --> P10
```

Phases 6 and 7 can run in parallel with 5 once the core is stable.

---

## 9. Milestones with dates (indicative, not promises)

| Milestone | Target | Content |
|-----------|--------|---------|
| M1 "It runs" | Week 4 | Phase 2 complete |
| M2 "It thinks" | Week 8 | Phase 3 complete |
| M3 "It remembers" | Week 11 | Phase 4 complete |
| M4 "It manages my day" | Week 16 | Productivity + Academic + Goals |
| M5 "It acts" | Week 22 | Computer control + first integrations |
| M6 "It anticipates" | Week 26 | Automation + reports |
| M7 "It's everywhere" | Week 36 | Interfaces |
| M8 "It's safe" | Week 40 | Hardening complete |

---

## 10. What will not be built

To keep the promise honest:

- No mobile native app before the PWA proves the flows.
- No voice assistant before the text interface is reliable.
- No bank/payment integration, ever.
- No cloud sync of health/finance by default.
- No 20 concurrent LLM agents.
- No Kubernetes. Docker Compose is correct for one user.
- No microservices split before a measured need.
