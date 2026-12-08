# NEXORA — Cost Model

**Currency:** USD. **Basis:** single user, local-first, December 2026 list prices. Prices are indicative and must be re-verified before enabling a provider.

---

## 1. Fixed costs

| Item | Local-only (recommended start) | With VPS | With Vercel |
|------|-------------------------------|----------|-------------|
| Compute | $0 (own laptop) | $5–7/mo (2 GB VPS) | $0 (free tier) |
| Database | $0 (local Postgres) | included in VPS | $0 (local) |
| Object storage / backups | $0 (local disk) | $1–2/mo | $1–2/mo |
| Domain | $0 | $10–12/yr | $10–12/yr |
| TLS | $0 (local) | $0 (Caddy) | $0 |
| **Monthly floor** | **$0** | **~$7** | **~$1** |

**Rule:** no paid resource is created without explicit approval. The default deployment is local and costs nothing.

---

## 2. Variable costs: LLM usage

Assumptions for a heavy personal use pattern:

| Activity | Calls/day | Avg tokens in | Avg tokens out |
|----------|-----------|---------------|----------------|
| Chat conversations | 15 | 3,000 | 500 |
| Intent classification (small model) | 40 | 400 | 60 |
| Daily brief (data-only path) | 1 | 2,000 | 700 |
| Weekly/monthly reports | 0.3 | 6,000 | 2,000 |
| Memory extraction | 20 | 1,500 | 200 |
| Embeddings (memory + docs) | 200 chunks | 300 | — |

### Monthly token volume (approx.)

```
Input:  (15×3,000 + 40×400 + 1×2,000 + 0.3×6,000 + 20×1,500) × 30 ≈ 2.9M tokens
Output: (15×500 + 40×60 + 1×700 + 0.3×2,000 + 20×200) × 30 ≈ 0.45M tokens
Embeddings: ~1.8M tokens (≈ 60M chars) — mostly one-time ingestion
```

### Scenario pricing (illustrative rates — verify at provider)

| Scenario | Input $/M | Output $/M | Monthly LLM cost |
|----------|-----------|-----------|------------------|
| Budget: small/fast model for classification + synthesis | 0.15 | 0.60 | **~$0.70** |
| Standard: mid-tier for chat, cheap for the rest | 1.50 | 6.00 | **~$7** |
| Premium: reasoning model for chat | 5.00 | 20.00 | **~$23** |
| Heavy research + long docs | mixed | mixed | **$25–45** |

Embeddings: one-time ~$0.05–0.20 for 20k memories + 5k documents at typical embedding prices; re-embedding is the only recurring risk.

**Budget guardrails (enforced in code):**
- Per-run ceiling: $0.25 (configurable).
- Per-day ceiling: $3.00 default; the orchestrator degrades to the cheap tier, then to data-only answers.
- Alert at 80% of the daily ceiling.
- `llm_calls` records every call; `usage_daily` rolls up for the dashboard.

---

## 3. Cost of *not* doing things

| Avoided cost | Saving |
|--------------|--------|
| No managed vector DB (Pinecone/Weaviate) | $0–25/mo |
| No managed Postgres (Neon/Supabase) | $0–25/mo |
| No Redis Cloud | $0–10/mo |
| No observability SaaS (Sentry/Datadog) | $0–30/mo |
| No orchestration platform (LangSmith etc.) | $0–40/mo |
| No GPU instance for local models | $0–200/mo |

Total avoided: **~$0–350/mo**, at the cost of self-hosting complexity — which is acceptable for one user on one machine.

---

## 4. Cost controls by phase

| Phase | Control |
|-------|---------|
| 2 | No AI calls at all. Zero variable cost. |
| 3 | Implemented: per-Mtok pricing on `ai.models` (unset by default), daily + per-run budget guards, `llm_calls` + `usage_daily` accounting, fake provider for offline dev/tests. Live calls only with a user-supplied key. |
| 4 | Embeddings batched; a hard cap on re-embed jobs. |
| 5 | No AI in CRUD paths; AI only on explicit user request. |
| 8 | Daily brief uses the data-only path by default; LLM summarization is opt-in. |
| 10 | Cost dashboard + weekly budget report. |

---

## 5. Infrastructure upgrade triggers

| Trigger | Action | Cost delta |
|---------|--------|-----------|
| Corpus > 200k chunks | Consider pgvectorscale or a dedicated vector DB | +$0–25/mo |
| Multi-device sync required | Encrypted relay on the VPS | +$0 (same VPS) |
| Always-on availability needed | Move API + worker to the VPS | +$7/mo |
| Two+ users | Revisit auth, backups, and quotas | +$0–10/mo |

---

## 6. What the user must decide before spending

1. Which LLM provider (one key is enough to start).
2. Whether the system runs only locally or also on a VPS.
3. A monthly AI budget ceiling (default $3/day = ~$90/mo worst case; typical usage ~$7/mo).

**No purchase, subscription, or cloud resource will be created by the agent at any point.**
