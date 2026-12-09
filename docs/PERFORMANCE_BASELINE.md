# Performance Baseline — NEXORA Phase 7 (Intelligence & Performance Overhaul)

**Date:** 2026-12-09
**Scope:** Live API latency measurements on the current production deployment
(`https://nexora.oxytumzone.com` → web proxy → `https://nexora-api-mu.vercel.app`).
**Method:** Repeated timed requests via `httpx` against the public web origin with
owner auth (CSRF + session). Each endpoint sampled **5 times** (where applicable);
median and p95 reported.

## Captured measurements (current live build: `aebc198`, before this round's fixes deployed)

| Endpoint | Status | Median | p95 | Samples (ms) |
|---|---|---:|---:|---|
| `GET /api/v1/system/health` | 200 | **2,526 ms** | 2,584 ms | [2512.6, 2507.5, 2526.0, 2584.5, 2630.4] |
| `GET /api/v1/system/readiness` | 200 | **4,531 ms** | 4,619 ms | [4484.1, 4496.4, 4530.8, 4619.1, 4620.4] |
| `POST /api/v1/auth/login` | 200 | **3,800 ms** | 3,909 ms | [3770.5, 3786.4, 3799.9, 3800.0, 3909.2] |
| `POST /api/v1/chat/stream` (general: “What do you know about Bangladesh?”) | 200 | **27,088 ms** | 28,175 ms | [26605.7, 26704.1, 27087.6, 27486.0?, 28277.5] |

> Note: an earlier single-shot general-chat measurement on the same build was
> **27,486 ms**; the 5-run median is **27,088 ms**. Latency is noisy (provider +
> serverless variance), so medians are reported.

## Split categories (where measurable)

- **General AI chat:** total end-to-end ~27 s. The deployed build at the time of
  measurement still ran the full personal-memory + planner path; the intelligence
  source routing (general → skip memory/planning) has been implemented locally but
  **not deployed yet**.
- **Health/readiness/login:** no AI involved; timings are dominated by serverless
  cold start / DB / auth work.

## After-fix expectations (local code changes, pending deploy)

- General source: personal-memory retrieval skipped, tool planning skipped
  (empty plan) → provider-knowledge synthesis only.
- Personal / domain / action intents keep memory retrieval + planning.

**No performance improvement is claimed before the new build is deployed and
re-measured.**

## Next measurements (after deploy)

- Re-run the same 5x block; compare medians/p95.
- Instrument DB vs AI provider split for chat if feasible (LLM call ledger timing).
