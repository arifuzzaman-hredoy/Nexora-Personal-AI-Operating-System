# NEXORA — Architecture Decision Records

Format: `ADR-NNN · Title · Status · Date`. Status: `accepted` | `proposed` | `superseded`.

---

## ADR-001 — Modular monolith, not microservices
**Status:** accepted · **2026-12-08**

**Context.** Single user, 16 GB laptop, one developer, 15 domains that reference each other (tasks ↔ projects ↔ goals ↔ academic).

**Decision.** One deployable API with strict internal module boundaries (`api → modules → repository → models`), one Postgres with per-domain schemas.

**Consequences.** Transactional consistency across domains; one migration history; low memory footprint. Requires discipline (enforced by an import-linter test) to keep modules from becoming a ball of mud. Extraction to services remains possible because modules only expose service interfaces.

**Alternatives rejected.** Microservices (operational cost, distributed transactions, no benefit at N=1); serverless functions (cold starts, awkward background jobs, local-control boundary).

---

## ADR-002 — Python/FastAPI backend + Next.js frontend
**Status:** accepted · **2026-12-08**

**Context.** The system needs strong AI/ML libraries (embeddings, document parsing, automation), typed APIs, and a premium dashboard.

**Decision.** FastAPI (async, Pydantic v2, OpenAPI-native) for the backend; Next.js App Router for the frontend, consuming generated types.

**Consequences.** Best-in-class AI ecosystem on the backend; a single source of truth for API contracts. Cost: two languages, two toolchains. Mitigated by generating TypeScript types from OpenAPI and failing CI on drift.

**Alternatives rejected.** All-TypeScript (weaker Python automation/document ecosystem); all-Python with server-rendered templates (poor fit for a rich dashboard).

---

## ADR-003 — PostgreSQL as the only datastore (relational + vector)
**Status:** accepted · **2026-12-08**

**Decision.** Postgres 17 with pgvector 0.8.7 for both relational data and embeddings. No Redis, no separate vector DB, no document store in v0.1.

**Consequences.** One backup, one transaction boundary, one thing to operate. HNSW handles ~100k chunks comfortably on this hardware. Revisit only if corpus or concurrency exceeds measured limits.

**Alternatives rejected.** Pinecone/Qdrant (extra service, extra cost, extra failure mode); SQLite (no pgvector, weak concurrent writes, no JSONB parity); MongoDB (weaker relational integrity for this domain).

---

## ADR-004 — 20 capability packs, one orchestrator
**Status:** accepted · **2026-12-08**

**Context.** The brief requires 20 specialized agents.

**Decision.** Implement one orchestrator with six stages and 20 declarative packs (prompt + tool subset + data scopes + model tier). Packs are data in the DB, versioned and testable.

**Consequences.** Consistent safety and cost accounting across all domains; specialization is real (distinct prompts/tools) without 20 runtimes. Sub-runs provide genuine delegation with scoped permissions.

**Alternatives rejected.** 20 separate LLM agents (inconsistent behavior, 20× cost, unmaintainable); one giant prompt with all tools (tool confusion, prompt bloat, weaker specialization).

---

## ADR-005 — Outbound-only local control agent
**Status:** accepted · **2026-12-08**

**Decision.** The Windows agent connects out via WSS; it never listens. Each action is individually signed, expiring, and capability-limited.

**Consequences.** No inbound port, no router configuration, no public exposure of computer control. Requires the API to be reachable by the agent (local or via a relay). Offline actions queue.

**Alternatives rejected.** Inbound HTTP server on the agent (exposes the machine); remote-desktop-style tunnels (over-broad, hard to audit).

---

## ADR-006 — Session-cookie auth for a single-user system
**Status:** accepted · **2026-12-08**

**Decision.** Argon2id passwords, opaque session tokens in `HttpOnly` cookies, double-submit CSRF, optional TOTP, re-auth for L5. No OAuth/OIDC provider in v0.1.

**Consequences.** Simple, auditable, no external identity dependency. Multi-user or SSO would require a new ADR.

**Alternatives rejected.** NextAuth (adds a dependency and an abstraction over something we must audit ourselves); JWT in localStorage (XSS-exposed); passkeys-only (good future option, not the default yet).

---

## ADR-007 — Deterministic-first intent routing
**Status:** accepted · **2026-12-08**

**Decision.** Rules/regex handle common commands before any LLM call. The LLM handles only unmatched or genuinely ambiguous input.

**Consequences.** Lower latency and cost; common paths are unit-testable without a model; the system still works (degraded) when the provider is down.

---

## ADR-008 — Provenance-first memory with explicit verification states
**Status:** accepted · **2026-12-08**

**Decision.** `verification_status ∈ {confirmed, unverified, disputed, rejected}` is mandatory; AI sources cannot write `confirmed`; confidence is required for non-user sources; every update creates a version row.

**Consequences.** The assistant can say "I'm not sure" honestly. Slightly more friction (user confirmations) in exchange for trustworthiness.

---

## ADR-009 — TypeScript 7 with a documented fallback
**Status:** accepted · **2026-12-08**

**Context.** `typescript@latest` is 7.0.2 (native compiler); ecosystem plugins may lag.

**Decision.** Pin 7.0.2. If any required tool (eslint plugin, Next type plugin) misbehaves, pin 5.9.3 repo-wide and record the reason here.

**Consequences.** Faster type-checking; small risk of tooling incompatibility, contained by the fallback.

---

## ADR-010 — Docker Compose for local, no Kubernetes
**Status:** accepted · **2026-12-08**

**Decision.** Compose with `db`, `api`, `worker`, `web`. Kubernetes is explicitly out of scope.

**Consequences.** Fits the hardware and the single-user model. A VPS deployment uses the same Compose file.

---

## ADR-011 — Approval hashes bind execution to intent
**Status:** accepted · **2026-12-08**

**Decision.** A proposal stores `sha256(tool + canonical(args))`. Approval executes only if the hash still matches and the target state is unchanged; otherwise it fails with `PROPOSAL_STALE`.

**Consequences.** Prevents "approve A, execute B" and time-of-check/time-of-use attacks by a compromised or confused agent.

---

## ADR-012 — No payments, no outbound messaging, ever, in code
**Status:** accepted · **2026-12-08**

**Decision.** The codebase contains no payment initiation and no automated message-sending capability. Drafting is allowed; sending is a human action.

**Consequences.** Some convenience is lost. A whole class of catastrophic failure is removed.

---

## ADR-013 — Metric registry before any analytics UI
**Status:** accepted · **2026-12-08**

**Decision.** Every displayed metric must have a `metric_definitions` row with a written formula and inputs. No composite "life score".

**Consequences.** Analytics are explainable and testable. Slower to add a new chart, which is the point.

---

## ADR-014 — Health and finance are local-only and column-encrypted
**Status:** accepted · **2026-12-08**

**Decision.** These domains default to `local_only` sync policy, deny-by-default scopes, and AES-GCM field encryption for free text.

**Consequences.** Cloud sync of these domains requires an explicit opt-in plus a new ADR covering the transport and key management.

---

## ADR-015 — Native runtime: PostgreSQL 18 + pgvector 0.8.1
**Status:** accepted · **2026-12-08**

**Context.** Phase 2 was planned against PostgreSQL 17 + pgvector 0.8.7, which is what `pgvector/pgvector:0.8.7-pg17` ships. This machine has no room for the Docker image (see `docs/ENVIRONMENT_AUDIT.md`), so development runs natively in WSL2 Ubuntu, where Ubuntu 26.04 provides `postgresql-18` and `postgresql-18-pgvector` 0.8.1.

**Decision.** Development and tests run on native PostgreSQL 18.7 + pgvector 0.8.1. Docker Compose uses `pgvector/pgvector:0.8.7-pg18`, keeping the major version aligned. Migrations and queries may use only features present in both (pgvector 0.8.x, HNSW, `halfvec`, `vector`; no 0.9-only functions).

**Consequences.** Both paths are PostgreSQL 18, so SQL and extension behaviour match; only the pgvector patch level differs (0.8.1 native, 0.8.7 in the image). `docs/DEPENDENCY_MATRIX.md`, `docs/DATABASE_DESIGN.md`, and `docs/DEPLOYMENT_GUIDE.md` are updated to say so. Upgrading the native pgvector package is a distro action, not a repo change.

**Alternatives rejected.** Installing PostgreSQL 17 from a third-party repository on WSL (extra APT surface, no functional gain); moving the Docker disk image to `G:` without approval.

---

## ADR-016 — Browser uses the Next.js origin; `/api` is rewritten to FastAPI
**Status:** accepted · **2026-12-08**

**Context.** The session cookie is `HttpOnly` + `SameSite=Lax` (ADR-006). A browser calling `http://127.0.0.1:8000` directly from a page served at `http://localhost:3000` is cross-origin, which drops the cookie and forces CORS plus a second origin in the cookie policy.

**Decision.** The browser only ever calls its own origin. `apps/web/next.config.ts` rewrites `/api/:path*` to `${API_INTERNAL_URL}/api/:path*` (default `http://127.0.0.1:8000`), and server components fetch `API_INTERNAL_URL` directly, forwarding the incoming cookie. The client bundle therefore has no absolute API URL, and `lib/api.ts` uses same-origin paths.

**Consequences.** Cookies stay same-origin, CORS is unnecessary in the browser, and CSRF defence is meaningful because the token can live in the response body. The proxy must not strip `X-CSRF-Token`; Compose sets `API_INTERNAL_URL=http://api:8000`. Running the API on a different port requires updating that variable, not the frontend code.

**Alternatives rejected.** `SameSite=None` cookies with CORS (weaker CSRF posture, more config); storing the session token in `localStorage` (XSS-exfiltratable).

---

## ADR-017 — Rate limiting is in-process for Phase 2
**Status:** accepted · **2026-12-08**

**Context.** The API runs as a single uvicorn process on one laptop. A distributed limiter needs Redis, which costs memory and an extra service to keep alive.

**Decision.** Fixed-window counters live in an `asyncio`-safe in-process store (`app/core/rate_limit.py`), keyed by bucket + IP for login and by session for authenticated buckets. Limits are documented in `docs/API_SPECIFICATION.md`.

**Consequences.** Correct for the current single-worker deployment and restart-resets counters, which is acceptable for local use. If the deployment ever runs more than one worker or replica, the limiter must move to Redis or Postgres **before** it is relied on; this is recorded as a Phase 10 task, not a silent limitation.

---

## ADR-018 — Provider protocol with a registry, fallback chain, and a gated fake
**Status:** accepted · **2026-12-08**

**Context.** NEXORA must speak to OpenAI, Anthropic, and any OpenAI-compatible endpoint, degrade gracefully when a provider fails, and still be fully testable offline with no API key.

**Decision.** One `Provider` protocol (`app/ai/providers/base.py`) with typed request/result/usage and an error taxonomy whose `retryable` flag drives bounded retries (rate-limit, timeout, 5xx). A `ProviderRegistry` loads enabled models from `ai.providers`/`ai.models`, decrypts keys on demand, and returns an ordered fallback chain (requested model first, then default, then tier distance). A deterministic `FakeProvider` satisfies the same protocol and is available when `AI_PROVIDER_MODE=auto` outside production (or `fake` explicitly), and is excluded in production/live mode.

**Consequences.** One call path regardless of vendor; retries are bounded and only on safe errors; tests and offline dev need no key. Production with no configured provider raises a clear `PROVIDER_NOT_CONFIGURED` error.

**Alternatives rejected.** Per-vendor orchestration (duplication); mocking the provider in tests (does not exercise the real pipeline).

---

## ADR-019 — Typed planner: strict JSON, never free-form execution
**Status:** accepted · **2026-12-08**

**Context.** The model must never hand back instructions that the orchestrator executes verbatim.

**Decision.** The planner returns a JSON document validated by Pydantic into a `Plan` (steps with a tool name, canonical args, dependency ids). `validate_plan` rejects unknown tools, invalid arguments, dependency cycles, and oversized plans; it topologically orders steps and coerces args through each tool's Pydantic schema. An invalid plan degrades to a chat-only answer with a warning instead of crashing or executing anything.

**Consequences.** Tool execution is always catalogue-validated; a confused model cannot invent a tool or malformed arguments. Planning never executes mutating tools — those become proposals.

---

## ADR-020 — Hash-bound, single-use approvals with re-authentication
**Status:** accepted · **2026-12-08** (extends ADR-011)

**Context.** Approving an action must bind to exactly the proposed tool and arguments, survive tampering, and require the owner to re-prove their identity.

**Decision.** A proposal stores `sha256(tool + canonical_json(args))`. Approve/reject writes one `ai.approvals` row (a unique constraint enforces one decision per proposal) and transitions the proposal under a row lock. Mutating approvals additionally require a single-use re-auth token (the Phase 2 grant) plus CSRF; the token is consumed even if the tool later fails. Execution re-checks the hash, expiry, and pause state.

**Consequences.** Approving A cannot execute B; replay and stale/tampered proposals are rejected (`PROPOSAL_STALE`, `PROPOSAL_EXPIRED`, `PROPOSAL_NOT_PENDING`). Autonomy pause blocks new mutating proposals and re-checks at execution.

---

## ADR-021 — SSE via Starlette StreamingResponse; httpx becomes a runtime dep
**Status:** accepted · **2026-12-08**

**Context.** Streaming chat answers to the browser should not add a new protocol dependency.

**Decision.** The orchestrator yields JSON-safe events (`run_started`, `step`, `token`, `proposal`, `synthesis_started`, `done`, `error`) and the route emits them with `text/event-stream` via Starlette's `StreamingResponse`. `httpx` (already a dev dependency) moves to runtime for the provider adapters.

**Consequences.** No new SSE library; the same generator serves both the fake and real providers. The request-scoped DB session stays open for the whole stream, so the orchestrator commits per stage.

**Alternatives rejected.** WebSockets (bidirectional complexity not needed for chat); a vendored SSE encoder (Starlette already provides framing).
