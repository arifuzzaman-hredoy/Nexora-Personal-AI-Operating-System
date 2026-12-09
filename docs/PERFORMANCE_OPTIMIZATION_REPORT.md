# Performance Optimization Report — Mission #3 Finalization

**Date:** 2026-12-09
**Baseline source:** `docs/PERFORMANCE_BASELINE.md` (deployed build `aebc198`)

## Baseline (before, deployed build `aebc198`)

| Endpoint | Status | Median | p95 | Samples |
|---|---|---:|---:|---|
| `GET /api/v1/system/health` | 200 | 2,526 ms | 2,584 ms | 5 runs |
| `GET /api/v1/system/readiness` | 200 | 4,531 ms | 4,619 ms | 5 runs |
| `POST /api/v1/auth/login` | 200 | 3,800 ms | 3,909 ms | 5 runs |
| `POST /api/v1/chat/stream` (general "Bangladesh" question, authenticated) | 200 | 27,088 ms | 28,175 ms | 5 runs |

Method: repeated timed `httpx` requests against the public web origin
(`https://nexora.oxytumzone.com` → Vercel web proxy → Vercel API → Neon).
Cold-start and warm effects are mixed in serverless medians; identical method
is reused after deployment for comparability.

## Root-cause classification

| Stage | Evidence | Classification |
|---|---|---|
| General AI chat ~27 s | Every turn ran personal-memory retrieval + an LLM planning call before synthesis, even for general questions | Backend orchestration (unnecessary sequential work) + provider latency |
| Health ~2.5 s / readiness ~4.5 s | No AI involved; dominated by serverless cold start + DB round trips to Neon | Deployment (cold start) + network/DB |
| Login ~3.8 s | Argon2id verification is intentionally expensive; plus cold start | Auth (by design) + deployment |

## Changes implemented (this release)

1. **Intelligence routing** (`app/ai/intelligence.py`): general/programming
   turns skip personal-memory retrieval and the planner LLM call (empty plan →
   synthesis only). Removes two sequential stages from the general path.
2. **Stage instrumentation:** `memory_retrieval_ms` and `plan_ms` per AI run;
   per-call planner/synthesis latencies already recorded in the LLM ledger.
3. **Database instrumentation** (`app/db/session.py`): per-statement duration
   counters, slow-query logging at `DB_SLOW_QUERY_MS` (statement text only,
   never parameters), transaction duration/error counters, and pool
   checkout/hold counters — surfaced on `/system/metrics` as
   `nexora_db_*` series when metrics are enabled.
4. **Durable Telegram idempotency** adds one indexed insert per webhook update
   (negligible vs AI latency; removes duplicate-work risk on retries).

## After measurements (deployed build `229b575`, same 5-run methodology)

Measured 2026-12-09 against the production web origin after migration
`0007_telegram_processed_updates` was applied to Neon and both Vercel
projects deployed the release commit.

| Endpoint | Median (after) | p95 (after) | Δ vs baseline |
|---|---|---|---|
| `GET /api/v1/system/health` | 2,989 ms | 3,057 ms | +463 ms (noise / cold-start variance; no improvement claimed) |
| `GET /api/v1/system/readiness` | 4,564 ms | 4,681 ms | +33 ms (unchanged) |
| `POST /api/v1/auth/login` | 3,925 ms | 4,226 ms | +125 ms (unchanged) |
| `POST /api/v1/chat/stream` (general) — total | **20,965 ms** | 21,215 ms | **−6,123 ms (−22.6%)** |
| `POST /api/v1/chat/stream` (general) — first token | 18,126 ms | 18,307 ms | provider-bound (see below) |

Samples (total, ms): health `[2469, 2728, 2989, 3057, 3064]`;
readiness `[4517, 4533, 4564, 4681, 4811]`;
login `[3749, 3872, 3925, 4226, 4299]`;
general chat total `[19430, 20382, 20965, 21215, 21908]`;
general chat first token `[16773, 17640, 18126, 18307, 18574]`.

Interpretation, honestly bounded:

- The **only measurable improvement** is general-chat total latency
  (median 27,088 → 20,965 ms). The removed sequential stages (personal-memory
  retrieval + planner LLM call) account for the delta; this is a measured
  before/after on equivalent questions, not a claim from skipped operations
  alone.
- First-token latency (~18 s) remains dominated by the free reasoning
  provider's generation time — the model emits no visible text until late in
  synthesis. Further chat-latency gains require provider/model selection
  changes, not application stages.
- Trivial endpoints (health/readiness/login) are unchanged within noise:
  serverless cold start + Neon round trips + Argon2id dominate, and no code
  change in this release targets them. No improvement is claimed there.
- General-chat quality verified live: meaningful Bangladesh answer, zero
  tool calls on the general path, model
  `openrouter:meta/muse-ember-1.1:free`, cost `$0.00`, warnings `[]`.

## Honest limitations

- Serverless cold starts dominate trivial endpoints; code changes cannot
  remove platform cold-start latency on the free tier.
- AI provider latency (free tiers) remains the largest single component of
  chat latency and varies by provider load; stage logs separate it from
  retrieval/planning time.
- No paid infrastructure was added. No performance improvement is claimed
  until the after-column is measured on the deployed build.
