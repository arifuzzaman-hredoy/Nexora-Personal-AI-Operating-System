# NEXORA

**A personal AI operating system — one system, one intelligence, your entire life.**

> **Status (2026-12-09): Phase 3 complete; Phases 4 + 5 + 6 implemented; free-only live AI, Neon, custom domain, and Vercel verified at $0.00 spend.**
> Live API and web are deployed on Vercel and connected to this GitHub repository for CI/CD. Neon PostgreSQL 18.7 + pgvector 0.8.7 are healthy, migrations are at `0006_phase6_platform`, and a hosted free model answered a real `system.health` tool call at **$0.00** with zero warnings. `https://nexora.oxytumzone.com` serves the app over TLS and the Telegram webhook is registered at the exact required URL; only the owner's Telegram account link remains. See [Final integration audit](docs/FINAL_INTEGRATION_AUDIT.md), [Production readiness](PRODUCTION_READINESS_REPORT.md), and [Vercel deployment](VERCEL_DEPLOYMENT_REPORT.md).

## Live deployment

| Surface | URL | Status |
|---------|-----|--------|
| Web app | `https://nexora.oxytumzone.com` | ✅ live (custom domain, TLS, Vercel production) |
| Web app (Vercel) | `https://nexora-web-psi-ten.vercel.app` | ✅ live (Vercel production) |
| API | `https://nexora-api-mu.vercel.app` | ✅ live (Vercel production) |
| GitHub | `https://github.com/arifuzzaman-hredoy/Nexora-Personal-AI-Operating-System` | ✅ public, MIT |
| CI/CD | GitHub → Vercel Git integration on `main` | ✅ auto-deploy verified |
| Database | Neon PostgreSQL 18.7 + pgvector 0.8.7 | ✅ live cloud primary |
| Free AI | OpenRouter `meta/muse-ember-1.1:free` | ✅ live, `$0.00`, tool calls pass |
| Telegram | `@my_nexora404_bot` | ✅ webhook registered; ⏳ owner `/start` + link pending |

**Honest boundary:** “live” above means a real timestamped HTTP response from the deployed service. The custom domain and Telegram webhook registration are verified. The only remaining Telegram step is the owner starting the bot and linking the account with a code; that is not claimed as done.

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
| Deploy | Docker Compose (local) · Vercel + Neon (cloud) | Zero fixed cost, local-first with a free cloud path |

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
| [Final Integration Audit](docs/FINAL_INTEGRATION_AUDIT.md) | Every live integration, evidence, blockers, and completion % |
| [Neon Live Report](NEON_LIVE_INTEGRATION_REPORT.md) | Database schema, migrations, pgvector, readiness evidence |
| [Telegram Live Report](TELEGRAM_LIVE_INTEGRATION_REPORT.md) | Webhook security, alias, linking, and registration status |
| [Free AI Verification](FREE_AI_PROVIDER_VERIFICATION.md) | Groq/OpenRouter live checks, benchmarks, and $0 policy |
| [Production Readiness](PRODUCTION_READINESS_REPORT.md) | Deploy gates, security findings, and pending owner actions |
| [Vercel Deployment](VERCEL_DEPLOYMENT_REPORT.md) | Projects, CI/CD, env vars, DNS, and rollback |
| [Phase 3 Verification](docs/PHASE3_VERIFICATION_REPORT.md) | Memory verification + integrity + security evidence |
| [Phase 4 Life Management](docs/PHASE4_LIFE_MANAGEMENT.md) | 15 domains + integrations + orchestrator + analytics |
| [Phase 5 Computer Control](docs/PHASE5_COMPUTER_CONTROL.md) | Computer control + workflows + scheduling + safety |
| [Mission Progress](docs/PHASE345_PROGRESS.md) | Checklist + commits + blocked items |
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

**One-click desktop:** `pwsh -File .\start_nexora_local.ps1` starts the API, the web app,
and the paired Windows agent with its loopback bridge (`127.0.0.1:8765`). With the agent
live, `/jarvis` and `/chat` execute safe PC commands and Edge Neural TTS on this machine
(no Vercel/Render/Neon hop) and fall back to the cloud automatically when it is off.
Use `-NoBrowser` to skip opening Jarvis and `-SkipAgent` for cloud-only. Bridge
allowlist/secret details: `apps/local-agent/README.md`.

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
