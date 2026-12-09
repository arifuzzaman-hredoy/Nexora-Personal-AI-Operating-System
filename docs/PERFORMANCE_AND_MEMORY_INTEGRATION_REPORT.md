# Performance & Memory Integration Report

**Date:** 2026-12-09 · **Baseline inspected:** `8b56dc2` (clean) · **Releases:** `dd5d2c4` (region), this docs/import release.
**Production:** `https://nexora.oxytumzone.com` (Vercel + Neon + Cloudflare). **Spend: $0.00** (free tier only).

## 1. Initial performance baseline (before any change, 5 runs each)

| Operation | Median | p95 |
|---|---:|---:|
| Health | 2,500 ms | 2,624 ms |
| Readiness | 4,528 ms | 4,563 ms |
| Login | 3,782 ms (1 run; limiter 5/60s) | — |
| Personal profile API | 4,544 ms | 4,554 ms |
| Tasks list | 4,515 ms | 4,582 ms |
| Analytics overview | 11,784 ms | 11,868 ms |
| Memory search | 4,887 ms | 4,956 ms |
| General chat total / TTFT | 20,093 / 17,210 ms | 20,093 / 17,210 ms |
| Personal chat total / TTFT | 23,352 / 20,582 ms | same |

## 2. Identified bottleneck (evidence, not speculation)

Every request had a multi-second floor even for single-query reads. Investigation:

- Neon host resolves to `ap-southeast-1` (Singapore) while **both Vercel projects ran in `iad1` (US East)** — each SQL round trip crossed the planet; multi-query endpoints (analytics: 11.8 s) amplified it linearly.
- Measured local session/query cost was milliseconds; API logs showed server-side durations in seconds; frontend was not the cause (login page 200 in ~200 ms).
- Secondary, unavoidable: Vercel cold starts (first sample of each series) and free-model generation latency (TTFT ~17 s).

## 3. Changes implemented

1. **Region alignment (root-cause fix):** Vercel `serverlessFunctionRegion` set to `sin1` for `nexora-api` and `nexora-web` via the Vercel API (project setting; verified `region=sin1`), redeployed. `regions: ["sin1"]` also recorded in both `vercel.json` files (intent documented; the project setting is authoritative).
2. **Owner context import tool** `scripts/import_owner_context.py` (JSON dataset, validation, dry-run preview, duplicate detection, `chatgpt_context_import` source attribution, rollback file).
3. **Backup script improvement:** `scripts/backup_postgres.py` now honors an explicit `DATABASE_URL` env override (used to back up Neon without editing `.env`).
4. Owner profile populated via the audited API (name, location, occupation, website, languages, bio).

## 4. Before / after (same methodology, after region fix)

| Operation | Before | After | Verdict |
|---|---:|---:|---|
| Health | 2,500 | **636** (p95 933; warm 178–460) | Improved; <300 ms only on warm requests (cold start remains) |
| Readiness | 4,528 | **229** | ✅ target <800 |
| Login | 3,782 | **1,033** | Improved (Argon2id cost remains) |
| Personal profile | 4,544 | **213** | ✅ |
| Tasks list | 4,515 | **234** | ✅ target <500 |
| Analytics overview | 11,784 | **293** | ✅ (was 40×) |
| Memory search | 4,887 | **210** | ✅ target <500 |
| General chat total | 20,093 | **3,449** | Improved 83% |
| General chat TTFT | 17,210 | **3,375** | Improved 80%; <1.5 s not reached (free provider generation) |
| Personal chat total | 23,352 | **3,130** | Improved 87% |
| Banglish chat total | 26,877 | **8,594** | Improved; provider variance high |

## 5. Frontend performance

No frontend code change was justified by measurement (page served in ~200 ms; the delay was server-side). Existing server/client split and build (34 routes) preserved; `next build` and typecheck pass.

## 6. Backend performance

Per-request stage timing already exists (`memory_retrieval_ms`, `plan_ms`, per-call provider latency in the LLM ledger, transaction timing, request `duration_ms`); with the region fix the DB no longer dominates. No speculative backend rewrite was performed.

## 7. Database performance

Root cause was network topology, not SQL. Post-fix DB-backed reads are 210–290 ms. No schema/index change was needed; no destructive change performed. Backups verified (see §11).

## 8. AI response performance

Remaining latency is provider generation (free OpenRouter model), not orchestration: general questions skip memory retrieval and planning; personal/action requests plan as before. Streamed via the existing SSE path (tokens arrive as generated; TTFT is provider-bound).

## 9. Streaming status

SSE streaming (`/api/v1/chat/stream`) preserved and measured (TTFT reported separately from total). Interruption/cancellation and failure fallbacks are covered by the existing regression suite.

## 10. Memory architecture

Existing schema reused: categories (personal/academic/career/skills/projects/preferences/goals/...), kinds, provenance fields (`source_type`, `source_id`, `source_ref`), confidence, verification status, versioning, soft-delete, embeddings, dedup/conflict detection. New this mission: tested import workflow (§11) and profile population. No migration was required.

## 11. Records imported

- **18 owner-context records** imported into production memory: 2 personal, 3 academic, 4 career/technical, 1 preferences (2 statements incl. communication preference), 5 projects, 1 goal, plus learning-preference and certification records.
- Source attribution: `source_type=import`, `source_ref=chatgpt_context_import`, `source_id=owner-context-<n>`, confidence 0.8, verification `unverified` (historical records must be owner-verified).
- Pre-import production backup: 497,390-byte dump, manifest SHA-256 verified, `pg_restore --list` OK, Alembic `0007`. Rollback IDs saved outside the repo (`nexora-owner-import-rollback.json`).
- No secrets, credentials, or excluded information were imported.

## 12. Memory retrieval test results

Live production probes after import:

- “What do you know about me?” → profile (name, location, occupation) + memory search cited, sensitive details excluded ✅
- “What am I studying?” → structured academic tables honestly empty, imported diploma context surfaced as **unverified memory** ✅
- “What is my current project?” → `projects.list` empty; imported projects listed as unverified, none claimed current ✅
- “What is my exam routine this week?” → honest “no exams scheduled” ✅
- Banglish personal question → Banglish answer ✅
- Memory search latency 210 ms median; dedup/conflict/soft-delete/owner isolation covered by the automated suite ✅

## 13. Personal AI test results

English, Bangla (script), Banglish conversations all answered in the matching language with $0.00 cost; personal questions use owner tools + memory; general questions avoid personal retrieval; action requests create approval proposals only (no execution). Missing information is stated honestly; nothing was invented.

## 14. Security test results

No security control was weakened. Import runs only for the single owner account, rejects secret-like fields, and records provenance. Existing probes remain green (401 unauth, CSRF 403, webhook secret 401, approval gates) and the full suite includes the 1,150-case route-security matrix.

## 15. Regression test results

- Backend full suite: **1,498 passed / 0 failed / 0 skipped** (1,493 + 5 new import-tool tests)
- Frontend: typecheck ✅ · 19/19 ✅ · production build ✅
- Ruff ✅ · Mypy ✅ · OpenAPI ✅ · Docs ✅ · Alembic check ✅ (local)

## 16. Deployment status

`dd5d2c4` region change pushed and redeployed (both projects Ready in `sin1`); documentation/import-tool release pushed after this report. No migration, no scheduler change, no credential change, no destructive operation.

## 17. Actual spend

**$0.00** — free Vercel Hobby, Neon free tier, Cloudflare free, free AI providers only.

## 18. Remaining limitations

- Cold starts still add 0.5–1.2 s to the first request per instance (platform, Hobby).
- Chat TTFT 3.4 s median is free-provider generation; the <1.5 s target is not reachable without changing models/providers (quality/cost trade-off left to the owner).
- Login ~1 s is largely Argon2id by design.
- Banglish chat latency varies with provider load (7–9 s observed).
- Imported historical records remain **unverified** until the owner confirms them in the Memory UI.
- Cache-hit-ratio and frontend-navigation-timing metrics are not implemented (no cache layer exists; navigation timing is browser-side) — documented rather than fabricated.

## 19. Owner actions required

1. Review/confirm the imported memories (Memory page) and correct anything inaccurate.
2. Optional onboarding content for study chapter/exam tracking (only what you supply is stored).
3. `ENABLE_METRICS` is already enabled; dashboard page shows live aggregates.
4. Telegram phone link, credential rotation, scheduler decision, mobile/desktop signing (see `docs/OWNER_ACTIONS.md`).

## Status summary

- **Implemented:** region alignment, import tool, backup override, profile population.
- **Tested:** 1,498 backend + 19 frontend + build/lint/types/docs/OpenAPI/alembic.
- **Deployed:** region change deployed; content release pushed.
- **Production verified:** latency re-measured, personal retrieval verified live, $0.00.
- **Blocked:** Android APK (SDK), iOS (macOS), signed desktop release, Telegram phone round-trip.
- **Requires owner action:** memory review, onboarding content, credential rotation, scheduler decision.
