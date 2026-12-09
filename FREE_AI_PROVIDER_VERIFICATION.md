# Free AI Provider Verification

**Date:** 2026-12-09
**Policy:** `AI_FREE_ONLY=true`, `AI_PAID_PROVIDERS_ENABLED=false`,
`AI_PAID_FALLBACK_ENABLED=false`, `AI_MAX_PAID_SPEND_USD=0`
**Spend:** **$0.00** — no paid provider was called at any point.

## Policy enforcement (live verified)

```text
GET /api/v1/ai/free-policy  (through the public web proxy)
{
  "free_only": true,
  "paid_providers_enabled": false,
  "paid_fallback_enabled": false,
  "max_paid_spend_usd": 0.0,
  "paid_spend_allowed": false
}
```

- Paid, unknown-billing, and unverified hosted models are refused by the
  registry before any network call (`PAID_PROVIDER_BLOCKED`).
- There is no automatic paid fallback: `AI_PAID_FALLBACK_ENABLED=false` and the
  budget guard uses `AI_MAX_PAID_SPEND_USD=0`.
- A hosted model becomes routable only after `/verify` stamps
  `last_verified_at` and the owner enables it.

## Groq (free tier) — LIVE VERIFIED (direct calls)

| Check | Result |
|-------|--------|
| Key validity | ✅ accepted |
| Models listed | 11 |
| Chat completion | ✅ `qwen/qwen3.8-27b` |
| Benchmark | ✅ PASS, `live_verified=true` |
| Orchestrator planner prompt (~8.5k tokens) | ❌ HTTP **413** (payload too large on free tier) |

The 413 is an upstream free-tier limit, not a code failure. The orchestrator
falls back to OpenRouter for large planner payloads, so a user request still
completes. This is recorded as a known limitation, not hidden.

## OpenRouter (free tier) — LIVE VERIFIED

| Check | Result |
|-------|--------|
| Key validity | ✅ accepted |
| Catalogue | 436 models, 15 free-tier |
| Registered free models | `meta/muse-ember-1.1:free`, `recursive/flint-v1.1:free`, `nvidia/nemotron-3.5-super-vl:free` |
| Verify + benchmark | ✅ recorded with `last_verified_at` |
| Production default chat | ✅ `openrouter:meta/muse-ember-1.1:free` |
| Real tool call | ✅ `system.health` → PostgreSQL 18.7 / pgvector 0.8.7 |
| Cost | **$0.000000** |
| Warnings | `[]` |

### Live production transcript (through the web proxy)

```text
POST /api/v1/chat/stream
message: "Use the system.health tool and tell me the database version and pgvector version."

→ tool: system.health status=ok duration_ms=4838
→ answer: "According to system.health: Database version: 18.7 (1a43115);
           pgvector version: 0.8.7"
→ model: openrouter:meta/muse-ember-1.1:free
→ cost_usd: 0.0
→ warnings: []
```

## Reliability fix: empty reasoning responses

During verification the reasoning model sometimes spent its whole token budget
on hidden reasoning and returned **zero visible content**. The orchestrator
previously accepted that as a successful run (empty answer). It now:

1. Treats a route that emits no visible text as a failed attempt
   (`EMPTY_RESPONSE`) and records it honestly in `ai.llm_calls`;
2. Tries the next free model in the route chain;
3. If all free routes are empty, returns a clear message instead of a blank
   answer.

The synthesis budget was also raised from 1200 to 3000 tokens
(`min(3000, model.max_output)`) so reasoning models have room to answer.
After this fix the same production request returned a normal answer with
`warnings: []`.

Verified by:
- unit tests (`orchestrator` selection),
- the live production request above,
- `/api/v1/ai/usage`: calls and tokens recorded, `cost_usd = 0.0`.

## Model catalogue (2026 IDs)

| Provider | Model | Role | State |
|----------|-------|------|-------|
| OpenRouter | `meta/muse-ember-1.1:free` | heavy / reasoning roles | verified, enabled |
| OpenRouter | `recursive/flint-v1.1:free` | fast roles | verified, enabled |
| OpenRouter | `nvidia/nemotron-3.5-super-vl:free` | vision-capable roles | verified, enabled |
| Groq | `qwen/qwen3.8-27b` | fast roles, direct | verified, enabled |
| fake | `fake/echo` | tests only | enabled in test env only |

12 `ai.agent_model_assignments` rows map the agent roles to these models.

## Cost accounting

```text
GET /api/v1/ai/usage
today:  calls=12  prompt_tokens=47549  completion_tokens=14162  cost_usd=0.0
```

Free-tier models return exactly `0.000000` from `calculate_cost` instead of
`None`, so runs are accountably free rather than "unpriced". Every paid path is
locked off; a paid call would require the owner to change multiple explicit
settings and break the documented policy.

## Verdict

Free-only AI is **live verified** end-to-end: real provider keys, real HTTP
completions, a real production tool call, and a real `$0.00` ledger. Paid
providers remain disabled and unreachable by fallback.
