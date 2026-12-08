# NEXORA — Phase 6 Free AI Model Ecosystem

**Date:** 2026-12-09 · **Status:** implemented + tested with fake/mocks; hosted-live `NOT VERIFIED` (no keys)

Principle: **FREE AI FIRST. ZERO AUTOMATIC PAID API SPENDING.**

## Cost lock (enforced, not advisory)

| Env | Default | Enforcement |
|---|---|---|
| `AI_FREE_ONLY` | `true` | Startup validator refuses boot if any paid switch is on while free-only is on |
| `AI_PAID_PROVIDERS_ENABLED` | `false` | Paid providers excluded from routing under free-only |
| `AI_PAID_FALLBACK_ENABLED` | `false` | Requires paid providers enabled (and free-only off) |
| `AI_MAX_PAID_SPEND_USD` | `0` | Must be 0 under free-only |

Defense in depth (three layers):
1. `ProviderRegistry.load()` filters out paid / `billing=unknown` / unverified `free_tier` models.
2. `ProviderRegistry.complete()`/`stream()` skip any paid route handed to them, recording `PAID_PROVIDER_BLOCKED` attempts; if *all* routes are blocked it raises `ProviderNotConfiguredError` instead of calling anyone.
3. `Orchestrator._guard_budget` raises `PaidProviderBlocked` (SSE error `PAID_PROVIDER_BLOCKED`) before any paid call; budgets still apply on top.

There is **no code path** from a free-quota failure to a paid provider. When no
verified free/local model exists, the run fails honestly with setup instructions.

## Model registry (`ai.models` + `0006_phase6_platform`)

Per model: provider, ids, display name, context/output, tier (fast/standard/reasoning),
`billing` (`free_local|free_tier|paid|unknown`), `hosting` (`hosted|local`),
tools/json/vision/coding/reasoning/audio/embedding flags, prices (nullable),
`rate_limits` JSON, `quota_note`, `last_verified_at`, `avg_latency_ms`, enabled/default.
`is_verified_free = free_local OR (free_tier AND last_verified_at set)`.

Providers carry `billing_class`, `hosting`, `data_policy_note`, `free_tier_note`.
Existing vendor shells: openai/anthropic = `paid` (locked), openai_compatible = `unknown` (locked until classified+verified), fake = `free_local` (dev/test only, always labelled).

## Providers integrated (adapters complete; live `NOT VERIFIED` without keys)

| Provider | Endpoint | Billing recorded | Notes |
|---|---|---|---|
| Groq | `https://api.groq.com/openai/v1` | `free_tier` unverified | Chat + Whisper STT + TTS endpoints wired |
| Cerebras | `https://api.cerebras.ai/v1` | `free_tier` unverified | OpenAI-compatible |
| OpenRouter | `https://openrouter.ai/api/v1` | `free_tier` unverified | `:free` models listed by vendor 2026-12 (Gemma 4, Nemotron 3…) still require verify |
| Hugging Face Router | `https://router.huggingface.co/v1` | `unknown` | Credits vary; conservative |
| GitHub Models | `https://models.github.ai/inference` | `free_tier` unverified | Token from GitHub settings |
| Google AI Studio | `generativelanguage.googleapis.com/v1beta/openai` | `free_tier` unverified | Gemini free tier per Google docs |
| Ollama (local) | `http://127.0.0.1:11434/v1` | `free_local` | Keyless; binary **absent** on this host → `BLOCKED (install)` |
| OpenAI / Anthropic | vendor | `paid` | Adapters kept; locked under free-only |

Research method: official vendor docs fetched directly 2026-12-09 (web search was
unavailable). No provider is classified free on marketing alone: hosted `free_tier`
rows stay **unroutable** until `POST /ai/models/{id}/verify` (one tiny live call) or a
passing benchmark stamps `last_verified_at`. Discovery (`POST /ai/models/discover`)
lands rows as `unknown` + disabled.

## Routing: roles, capabilities, fallback

Logical roles (`ai.agent_model_assignments`): orchestrator, research, coding, devops,
academic, memory, planning, document, vision, voice, classification, verification.
They are *routing hints inside the one orchestrator* — tool execution still passes
the central registry/permissions/approvals; no independent agent loops exist.

`ProviderRegistry.route(preferred=chain, needs_tools/json/vision/coding/reasoning/audio)`:
free-only gate → capability fit (narrows only if some route fits) → explicit request →
role chain order → default → tier distance. Fallback = bounded retries across the
ordered chain (existing behaviour), then honest failure. Local models sort by the
same rules; on this CPU-only host prefer 3B–7B quantized models, one at a time.

## Benchmarks

`POST /ai/models/{id}/benchmark` runs suite `nexora-core-v1` (math, strict JSON,
Bangla, code) through the model's own provider, stores score/latency/per-case detail
in `ai.model_benchmarks`. Without credentials it returns `409 NOT_VERIFIED` (tested).
A full pass on a hosted model stamps verification; a pass on `fake` proves only the
harness. No marketing claims are trusted.

## Embeddings

Unchanged and safe: fake 384-dim verified offline; OpenAI adapter implemented,
live `pending_credentials`. Switching dimensions requires the existing re-embed flow;
the registry warns that `nomic-embed-text` (768-dim) needs a memory migration first.
Nothing silently changes vector dimensions.

## UI (`/ai-models`)

Free-only banner + routable/blocked lists, provider cards (encrypted key entry —
keys never returned, only `configured` + hint), model table (billing badges,
capabilities, verification/latency, Verify/Benchmark/Enable/Default), manual
registration, discovery, and per-role assignment selects. Paid rows show *locked*.

## User actions to go live (no chat secrets — UI only)

1. Pick a free provider → open its official console → create a free API key.
2. **AI Models → Save key** (encrypted at rest), **Enable**, **Verify**.
3. Assign it to roles; chat uses it immediately. Quota exhaustion → try another
   verified free provider or a local model; never paid automatically.

**Status:** registry/routing/benchmark/UI `COMPLETE` (tested); every hosted model
`MOCKED`/`NOT VERIFIED` until step 2 succeeds on a real key; Ollama `BLOCKED` (not installed).
