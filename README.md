# NEXORA

**A personal AI operating system — one system, one intelligence, your entire life.**

> **Status: Phase 0 & Phase 1 complete (design). Phase 2 not started.**
> Nothing in this repository is running yet. This README describes the intended system and the verified design; it does not claim working features.

---

## What this is

NEXORA is a local-first, permission-controlled platform that unifies personal management, productivity, academics, skills, career, projects, health, relationships, finances, knowledge, and computer automation behind a single interface and a single memory.

It is built as a **modular monolith** with one orchestrator and 20 declarative capability packs — not 20 independent LLM agents.

## Design at a glance

| Layer | Choice | Why |
|-------|--------|-----|
| Backend | Python 3.12 · FastAPI · SQLAlchemy 2.1 · Alembic | Typed, async, mature ecosystem |
| Frontend | Next.js 16 · React 19 · TypeScript 7 · Tailwind 4 | SSR + typed contracts |
| Data | PostgreSQL 17 + pgvector 0.8.7 | One store for relational + semantic |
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

## Repository layout (planned)

```
apps/
  api/            FastAPI backend + worker
  web/            Next.js dashboard
  local-agent/    Outbound-only Windows automation agent
packages/
  contracts/      Generated OpenAPI types + shared schemas
infra/
  docker/         Dockerfiles, compose, init SQL
docs/             Architecture and operations documentation
scripts/          dev, migrate, seed, backup, verify
```

## Quickstart

**Not available yet.** The commands below are the target for Phase 2 and will be verified before this section claims they work.

```bash
# Prerequisite: Docker Desktop running, .env created from .env.example
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python -m scripts.seed
# open http://localhost:3000
```

## Principles (enforced, not aspirational)

1. Never claim an integration works without a live, recorded verification.
2. AI-inferred facts are stored as `unverified` — never silently promoted.
3. Every mutating action is permission-gated in code, not in a prompt.
4. Every action is audited; the audit log is hash-chained.
5. Health and financial data are encrypted, scoped, and local by default.
6. No money moves, no messages are sent, no files are deleted without explicit human approval.

## License

Private, unpublished. Do not distribute without the owner's authorization.
