# NEXORA

**A personal AI operating system — one system, one intelligence, your entire life.**

> **Status: Central Memory & Knowledge Intelligence complete (Phases 0–4 on the 10-phase roadmap / Phase 3 under the 6-phase MVP).**
> The API, web shell, authentication, audit log, PostgreSQL 18 + pgvector 0.8.1 database, AI brain (provider gateway, typed planner, tool registry, approvals, streaming chat), and Central Memory (versioned CRUD, conflict resolution, document ingestion, hybrid search, sensitivity/domain access control, embedding provider switching, `/memory` dashboard, retrieval evaluation) run and are verified on this machine. Life-management packs (Phase 5+) remain planned — see [Implementation Status](IMPLEMENTATION_STATUS.md) for the evidence.

---

## What this is

NEXORA is a local-first, permission-controlled platform that unifies personal management, productivity, academics, skills, career, projects, health, relationships, finances, knowledge, and computer automation behind a single interface and a single memory.

It is built as a **modular monolith** with one orchestrator and 20 declarative capability packs — not 20 independent LLM agents.

## Design at a glance

| Layer | Choice | Why |
|-------|--------|-----|
| Backend | Python 3.12 · FastAPI · SQLAlchemy 2.1 · Alembic | Typed, async, mature ecosystem |
| Frontend | Next.js 16 · React 19 · TypeScript 7 · Tailwind 4 | SSR + typed contracts |
| Data | PostgreSQL 18 + pgvector 0.8.x | One store for relational + semantic |
| AI | Provider gateway (OpenAI · Anthropic · Gemini · OpenAI-compatible) | No vendor lock-in, cost-aware fallback |
| Agents | 1 orchestrator + 20 capability packs | Specialization without 20 runtimes |
| Automation | APScheduler worker · Playwright · outbound-only local agent | Works on a laptop |
| Deploy | Docker Compose, loopback-only | Zero fixed cost, local-first |

## Documentation

| Doc | Contents |
|-----|----------|
| [Environment Audit](docs/ENVIRONMENT_AUDIT.md) | Hardware, toolchain, blockers (read this first) |
| [Project Vision](docs/PROJECT_VISION.md) | Problem, principles, success metrics |
| [System Architecture](docs/SYSTEM_ARCHITECTURE.md) | Containers, layers, request lifecycle, hybrid topology |
| [Agent Architecture](docs/AGENT_ARCHITECTURE.md) | Orchestrator stages, 20 packs, permission levels |
| [Database Design](docs/DATABASE_DESIGN.md) | Full schema catalog, indexes, retention |
| [Memory Architecture](docs/MEMORY_ARCHITECTURE.md) | Provenance, tiers, retrieval, contradictions |
| [Security Architecture](docs/SECURITY_ARCHITECTURE.md) | Threat model, auth, secrets, local-agent hardening |
| [Integration Matrix](docs/INTEGRATION_MATRIX.md) | Every external service and its honest status |
| [API Specification](docs/API_SPECIFICATION.md) | Endpoints, errors, SSE, device protocol |
| [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md) | Phases, exit criteria, milestones |
| [Testing Strategy](docs/TESTING_STRATEGY.md) | Pyramid, security matrix, eval harness |
| [Deployment Guide](docs/DEPLOYMENT_GUIDE.md) | Setup, backup, restore, runbook |
| [Dependency Matrix](docs/DEPENDENCY_MATRIX.md) | Verified versions and compatibility |
| [Risk Assessment](docs/RISK_ASSESSMENT.md) | 30 risks with scores and mitigations |
| [Cost Model](docs/COST_MODEL.md) | $0 floor, LLM scenarios, guardrails |
| [Complexity Estimate](docs/COMPLEXITY_ESTIMATE.md) | Honest sizing |
| [Implementation Status](IMPLEMENTATION_STATUS.md) | What is actually done vs. planned |
| [Decisions](ARCHITECTURE_DECISIONS.md) | ADRs |
| [Roadmap TODO](TODO.md) · [Changelog](CHANGELOG.md) | Work tracking |

## Repository layout

```
apps/
  api/            FastAPI backend (app/, alembic/, tests/, Dockerfile)
  web/            Next.js dashboard (app/, components/, lib/, Dockerfile)
  local-agent/    Outbound-only Windows automation agent      (Phase 6)
packages/
  contracts/      Committed OpenAPI contract (scripts/export_openapi.py)     (Phase 3)
infra/
  docker/         Reserved for compose helpers / init SQL
docs/             Architecture and operations documentation
scripts/          setup_postgres_wsl.sh, verify_docs.py, export_openapi.py, smoke_e2e.py
```

## Quickstart (native, verified on 2026-12-08)

Prerequisites: WSL2 Ubuntu with Python 3.12 and Node 22 on the Windows host.

```bash
# 1. Database: PostgreSQL 18 + pgvector, role, nexora + nexora_test, extension
bash scripts/setup_postgres_wsl.sh

# 2. API
cd apps/api
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# 3. Web (second terminal, repository root)
npm install
npm run dev            # http://localhost:3000
```

Open `http://localhost:3000` and create the owner account on first run. Secrets live in
`.env` (copy `.env.example`); the app refuses to start with a missing or short master key.

**AI providers:** with no key configured, chat runs on the deterministic offline provider
(available outside production). Add a real key under **Settings → AI** (encrypted at rest)
to use OpenAI, Anthropic, or any OpenAI-compatible endpoint. See `docs/COST_MODEL.md` for
budget behaviour.

**Docker Compose** is prepared (`docker compose up -d --build`) but not run here: the Docker
disk image is on `C:` with ~11.6 GB free. See `docs/DEPLOYMENT_GUIDE.md` §1 before using it.

Tests: `cd apps/api && python -m pytest` (backend, real Postgres) ·
`npm run typecheck` and `npm run build` (frontend).

## Principles (enforced, not aspirational)

1. Never claim an integration works without a live, recorded verification.
2. AI-inferred facts are stored as `unverified` — never silently promoted.
3. Every mutating action is permission-gated in code, not in a prompt.
4. Every action is audited; the audit log is hash-chained.
5. Health and financial data are encrypted, scoped, and local by default.
6. No money moves, no messages are sent, no files are deleted without explicit human approval.

## License

Private, unpublished. Do not distribute without the owner's authorization.
