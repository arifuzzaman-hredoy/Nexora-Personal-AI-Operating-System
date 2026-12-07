# NEXORA — System Architecture

**Status:** Proposed (Phase 1) · **Version:** 0.1.0 · **Last updated:** 2026-12-08

---

## 1. Architectural stance

NEXORA is a **modular monolith with a hard process boundary for anything that touches the operating system**. This is deliberate:

- A modular monolith gives transactional consistency across life modules (one Postgres, one migration history) and is deployable on a 16 GB laptop.
- Microservices would multiply memory cost, operational surface, and failure modes for a single-user system. That is the wrong trade at this scale.
- The **local control agent** is the one true separate process, because it runs with Windows-level privileges and must never be reachable from the network.
- Every module is already isolated behind a service interface + its own DB schema namespace, so extracting a service later is a mechanical change, not a rewrite.

**Rule:** modules may call other modules only through their public service interface, never through each other's tables.

---

## 2. System context

```mermaid
flowchart TB
    U["User<br/>(browser / desktop / mobile / Telegram / voice)"]

    subgraph NEXORA["NEXORA"]
        WEB["Web Dashboard<br/>Next.js 16"]
        API["Core API<br/>FastAPI"]
        WORK["Job Worker<br/>scheduler + monitors"]
        LA["Local Control Agent<br/>Windows / WSL"]
        DB[("PostgreSQL 17<br/>+ pgvector")]
    end

    subgraph EXT["External (opt-in, per-provider)"]
        LLM["LLM Providers<br/>OpenAI · Anthropic · Gemini<br/>OpenAI-compatible (Ollama, OpenRouter)"]
        GH["GitHub API"]
        CAL["Calendar (CalDAV / Google)"]
        TG["Telegram Bot API"]
    end

    U -->|HTTPS| WEB
    U -->|HTTPS| API
    WEB -->|REST + SSE| API
    API <--> DB
    WORK <--> DB
    API -->|outbound WSS| LA
    LA -->|OS automation| U
    API -->|HTTPS, key per provider| LLM
    API -->|HTTPS| GH
    API -->|HTTPS| CAL
    WORK -->|HTTPS| TG

    LA -.->|never inbound| API
```

**Trust boundary:** everything inside `NEXORA` is trusted code on the user's machine. The browser is semi-trusted (CSRF + XSS defenses). The local agent is *high-privilege* and is therefore authenticated per-action, not per-session.

---

## 3. Container view

```mermaid
flowchart LR
    subgraph Browser
        UI["React 19 Client Components"]
    end

    subgraph Next["apps/web (Next.js 16, App Router)"]
        SRV["Server Components<br/>BFF proxies"]
        UI --> SRV
    end

    subgraph Core["apps/api (FastAPI)"]
        direction TB
        MW["Middleware<br/>auth · CSRF · rate limit · request-id · audit"]
        ROUTES["API Routers /api/v1"]
        SVC["Module Services<br/>domain logic"]
        AG["Agent Orchestrator<br/>planner · router · executor"]
        TOOLS["Tool Registry"]
        AIGW["AI Gateway<br/>provider adapters · fallback · cost"]
        MEM["Memory Service<br/>write · search · version"]
        REP["Reporting Engine<br/>metric registry"]
        JOBS["Scheduler / Job Queue"]
        MW --> ROUTES --> SVC
        ROUTES --> AG --> TOOLS
        AG --> AIGW
        AG --> MEM
        SVC --> MEM
        SVC --> REP
        JOBS --> SVC
        JOBS --> AG
    end

    subgraph Data["Data layer"]
        PG[("Postgres 17<br/>relational + JSONB")]
        VEC[("pgvector<br/>HNSW index")]
        FS[("Local files<br/>encrypted blobs")]
        PG --- VEC
    end

    SRV -->|HTTP| MW
    SVC --> PG
    MEM --> VEC
    MEM --> PG
    SVC --> FS
```

### Runtime processes

| Process | Purpose | Restart policy |
|---------|---------|----------------|
| `api` | HTTP + SSE, all synchronous work | always |
| `worker` | scheduled jobs, monitors, long-running agent runs | always |
| `web` | Next.js server (SSR + BFF) | always |
| `local-agent` | Windows automation, outbound WS only | on user login |
| `postgres` | storage | always |

The API and worker share the same codebase and the same DB, but different entrypoints. This avoids a message-broker dependency in v0.1 while keeping a clean seam for Redis/Celery later.

---

## 4. Layering (clean architecture)

```
apps/api/app/
├── core/          # config, db session, logging, errors, security primitives
├── api/v1/        # HTTP routers — validation + authz + serialization ONLY
├── modules/       # domain modules, one package per life domain
│   └── tasks/
│       ├── models.py      # SQLAlchemy tables (schema: tasks)
│       ├── schemas.py     # Pydantic in/out contracts
│       ├── service.py     # business rules — the only public surface
│       ├── repository.py  # queries (no business logic)
│       └── router.py      # thin HTTP adapter
├── agents/        # orchestrator, capability packs, prompts
├── ai/            # provider adapters, model registry, token/cost accounting
├── memory/        # memory write pipeline, retrieval, embeddings
├── jobs/          # scheduler, job handlers, monitors
└── tools/         # tool registry + implementations exposed to agents
```

**Dependency rule:** `api → modules → repository → models`. `agents` may call `modules.services` and `tools`. `modules` must never import `agents`. Enforced by an import-linter test in CI.

### Module contract

Every life module implements the same interface, which is what makes the Master Agent able to treat 15 domains uniformly:

```python
class DomainModule(Protocol):
    name: str                      # "academic"
    capabilities: list[Capability] # declarative, used for routing
    async def summary(self, ctx) -> ModuleSummary: ...
    async def search(self, q: str, limit: int) -> list[MemoryHit]: ...
    async def health(self) -> HealthStatus: ...
```

---

## 5. Request lifecycle (chat with tools)

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant W as Web (Next.js)
    participant A as API
    participant O as Orchestrator
    participant AI as AI Gateway
    participant T as Tool
    participant D as Postgres

    U->>W: "Plan my week, I have an exam on the 19th"
    W->>A: POST /api/v1/chat/stream (SSE)
    A->>A: authn + authz + rate limit + request_id
    A->>O: run(user_msg, mode, permissions)
    O->>D: load short-term context + profile slice
    O->>O: classify intent → capability set
    O->>AI: plan(prompt, tools_subset)
    AI-->>O: plan: [read_tasks, read_calendar, read_exams, propose_schedule]
    O->>T: execute read-only tools (L0/L1) in parallel
    T->>D: queries
    T-->>O: results
    O->>AI: synthesize(plan + results)
    AI-->>O: answer + proposed actions
    O->>D: audit_log(run, steps, tool calls, cost)
    O-->>A: token stream + action proposals
    A-->>W: SSE chunks
    W-->>U: rendered answer + approval cards
    U->>W: Approve "create 4 study blocks"
    W->>A: POST /api/v1/approvals/{id}/approve
    A->>T: execute at L3/L4 with idempotency key
    T->>D: write + audit
```

**Invariants:**
- Read-only tools run inline. Mutating tools are *never* executed in the planning step; they become `action_proposals` requiring an approval token.
- Every LLM call is recorded in `llm_calls` (model, tokens, latency, cost, fallback chain).
- A run is replayable from `agent_runs` + `agent_steps`.

---

## 6. Hybrid local/cloud topology

```mermaid
flowchart TB
    subgraph Local["Local machine (default)"]
        direction TB
        L1["Web + API + Worker + Postgres<br/>Docker Compose"]
        L2["Local Agent<br/>Win32 / PowerShell / Playwright"]
        L3["Local files & encrypted vault"]
        L1 --- L2
        L1 --- L3
    end

    subgraph Cloud["Cloud (optional)"]
        C1["VPS: API + Worker (no local control)"]
        C2["Managed Postgres"]
        C3["Vercel: web frontend"]
        C4["Encrypted relay (Phase 9)"]
    end

    L1 -->|"outbound HTTPS only<br/>explicit per-provider consent"| C1
    L1 -->|"outbound HTTPS"| C3
    C4 <-->|"WSS, device token,<br/>no inbound port"| L2
```

**Hard rules:**
1. The local agent dials **out**, never listens. Its socket is authenticated with a per-device token + rotating nonce; every action carries an `action_request` ID and an expiry.
2. Cloud deployments never receive local-control scopes. `device.capabilities` are checked server-side against the deployment's `deployment_scope` (`local` | `cloud`).
3. Data sync is per-table and opt-in. Health and finance tables default to `local_only` and are excluded from sync unless the user flips the flag.

---

## 7. Cross-cutting concerns

### 7.1 Configuration
`pydantic-settings` loads `.env` → typed settings. Startup fails loudly on missing required values. Secrets are never logged; a `SecretStr` wrapper redacts on repr/serialization.

### 7.2 Error handling
Single error envelope:

```json
{ "error": { "code": "TASK_NOT_FOUND", "message": "…", "request_id": "…", "details": {} } }
```

Domain errors map to HTTP codes via a registry. Unexpected exceptions are logged with a stack trace and returned as `INTERNAL_ERROR` with only the `request_id`.

### 7.3 Idempotency
All mutating endpoints accept `Idempotency-Key`. Stored in `idempotency_keys` with the response hash for 24 h. Agent tool calls generate deterministic keys from `(run_id, step_id, tool, args_hash)`.

### 7.4 Observability
- Structured JSON logs (`structlog`) with `request_id`, `user_id`, `run_id`, `module`.
- Prometheus `/metrics` (optional profile): request latency, LLM tokens/cost, job outcomes, queue depth.
- Audit log is separate from application logs and is append-only (hash-chained).

### 7.5 Time and timezone
All timestamps are `timestamptz` in UTC. The user's IANA timezone lives in `user_settings`. "Today" is always computed in the user's timezone, never the server's. Date-only fields use `date`.

### 7.6 Offline behavior
The dashboard reads from the local API; if the API is down, the UI shows a degraded state rather than fabricated data. No silent retries of mutating calls.

---

## 8. Scaling path (only when justified)

| Trigger | Change |
|---------|--------|
| > 2 concurrent users or heavy job load | Add Redis + separate worker pool |
| Document corpus > 200k chunks | Move embeddings to a dedicated index (pgvectorscale or Qdrant) |
| Multiple devices needing sync | Add encrypted relay service, per-record CRDT-free last-write-wins with vector clocks |
| Team use | Extract `memory` and `agents` into services behind gRPC |

None of these are built now. The interfaces (`JobQueue`, `VectorStore`, `SyncTransport`) exist as Protocols so the swap is contained.

---

## 9. Architecture decision records

See [`../ARCHITECTURE_DECISIONS.md`](../ARCHITECTURE_DECISIONS.md). Key decisions: modular monolith (ADR-001), FastAPI + Next.js (ADR-002), Postgres-only storage with pgvector (ADR-003), declarative capability packs instead of 20 agents (ADR-004), outbound-only local agent (ADR-005), single-user auth with session cookies (ADR-006).
