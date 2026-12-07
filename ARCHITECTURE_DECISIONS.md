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
