# NEXORA Architecture (Overview)

**Date:** 2026-12-09 · **Status:** current production architecture at `848023d` + this release.

This file is the short map. The detailed design records remain:
`docs/SYSTEM_ARCHITECTURE.md` (containers/lifecycle), `docs/AGENT_ARCHITECTURE.md`
(orchestrator), `docs/DATABASE_DESIGN.md`, `docs/MEMORY_ARCHITECTURE.md`,
`docs/SECURITY_ARCHITECTURE.md`, `docs/CORE_INTELLIGENCE_ARCHITECTURE.md`.

## One system, many shells

```text
Web (Next.js, Vercel) ─┐
Desktop (Tauri shell) ─┤  all load the same web app / API identity
Mobile (Capacitor) ────┤
PWA (installable web) ─┘
        │
        ▼   HTTPS + session cookie + CSRF (same rules everywhere)
FastAPI (Vercel nexora-api)
  ├─ auth/sessions/TOTP/reauth · settings · audit (hash-chained)
  ├─ AI: intent classifier → orchestrator → planner → tools/proposals → synthesis
  ├─ memory: hybrid vector+FTS retrieval, graph, onboarding, documents
  ├─ life domains, workflows+scheduler, notifications, devices
  └─ integrations: Telegram webhook (durable ledger), encrypted connections
        │
        ▼
Neon PostgreSQL 18.7 + pgvector 0.8.7 (migrations 0001–0007)
Telegram Bot API (outbound replies via webhook responses/sends)
```

Invariants: one user identity and owner-isolation model; one permission and
approval system (mutating tools never execute from planning or Telegram);
retrieved memory is untrusted context; free-only AI
(`AI_FREE_ONLY=true`, max paid spend $0) enforced at startup and per call;
no interface keeps its own memory, AI personality, or data store.

## Environments

| Env | Where | Database |
|---|---|---|
| development/test | WSL2 native PostgreSQL (`nexora`, `nexora_test`) | local |
| production | Vercel (`nexora-api`, `nexora-web`), `nexora.oxytumzone.com` | Neon (`DATABASE_PRIMARY=neon`, NullPool) |

See `docs/PLATFORM_INTEGRATION.md` for per-interface sync/auth details and
`docs/FINAL_COMPLETION_AUDIT.md` for the verified component inventory.
