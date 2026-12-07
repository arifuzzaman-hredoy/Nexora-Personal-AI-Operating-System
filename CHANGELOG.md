# Changelog

All notable changes to NEXORA are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [SemVer](https://semver.org/).

---

## [Unreleased]

### Added — 2026-12-08 (Phase 0)
- Environment audit: hardware, toolchain, WSL2, disk, Git, credentials, ports.
- Documented three hard constraints: near-full `C:` drive, stopped Docker daemon, no GPU.

### Added — 2026-12-08 (Phase 1)
- `docs/PROJECT_VISION.md` — problem, principles, success metrics, safety invariants.
- `docs/SYSTEM_ARCHITECTURE.md` — context/container diagrams, layering, request lifecycle, hybrid topology.
- `docs/AGENT_ARCHITECTURE.md` — 6-stage orchestrator, 20 capability packs, L0–L5 enforcement.
- `docs/DATABASE_DESIGN.md` — 18 schemas, ~70 tables, indexes, retention, sizing.
- `docs/MEMORY_ARCHITECTURE.md` — provenance, tiers, write pipeline, hybrid retrieval formula, contradiction handling.
- `docs/SECURITY_ARCHITECTURE.md` — threat model, auth, secrets, local-agent hardening, injection defense, acceptance criteria.
- `docs/INTEGRATION_MATRIX.md` — every integration with honest status (`adapter` / `unconfigured`).
- `docs/API_SPECIFICATION.md` — conventions, endpoints, SSE, device protocol, webhooks.
- `docs/DEVELOPMENT_ROADMAP.md` — phases, exit criteria, milestones.
- `docs/TESTING_STRATEGY.md` — pyramid, security matrix, eval harness, CI.
- `docs/DEPLOYMENT_GUIDE.md` — setup, backup/restore, runbook, acceptance checklist.
- `docs/DEPENDENCY_MATRIX.md` — live-verified versions and compatibility.
- `docs/RISK_ASSESSMENT.md` — 30 scored risks.
- `docs/COST_MODEL.md` — $0 floor, LLM scenarios, guardrails.
- `docs/COMPLEXITY_ESTIMATE.md` — honest sizing.
- Root: `README.md`, `TODO.md`, `IMPLEMENTATION_STATUS.md`, `ARCHITECTURE_DECISIONS.md` (14 ADRs), `.gitignore`, `.env.example`.
- Initial monorepo directory skeleton.

### Not yet implemented
- No application code, database, service, test, or integration exists.
- All integrations are `unconfigured`. No live API call has been made.

---

## [0.1.0] — not released

Planned MVP: Phase 2 (infra/auth), Phase 3 (AI brain), Phase 4 (memory), Productivity + Academic + Goals, daily brief.
