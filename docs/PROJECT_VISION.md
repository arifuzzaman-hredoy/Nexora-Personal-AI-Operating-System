# NEXORA — Project Vision

> **One system. One intelligence. Your entire life.**

---

## 1. Problem statement

A person's life is fragmented across 15+ disconnected tools: a task app, a calendar, a notes app, a study tracker, a fitness app, a spreadsheet for money, GitHub for code, a browser full of research, and a chat window that forgets everything after the session ends. The cost is not the subscriptions — it is the **context switching, the lost history, and the absence of a single intelligence that understands the whole picture**.

Existing assistants fail in three specific ways:

1. **Amnesia.** They cannot remember that you have an exam in 12 days, that your sleep dropped 20% this month, and that your side project has been idle for three weeks.
2. **No agency with accountability.** They either cannot act, or they act invisibly and irreversibly.
3. **No trust boundary.** They cannot distinguish a confirmed fact from a guess, or a safe action from a dangerous one.

## 2. Vision

NEXORA is a **Personal AI Operating System**: a single, local-first, permission-controlled intelligence that owns the user's context, coordinates specialized capabilities, and executes approved work — with a complete audit trail of everything it knows and everything it did.

## 3. Product principles

| Principle | Concrete meaning |
|-----------|------------------|
| **One interface, many capabilities** | A single dashboard and conversation surface. No module is a separate app. |
| **Memory is a first-class subsystem** | Every fact has provenance, confidence, and an edit/delete path. |
| **Deterministic core, probabilistic edge** | Scheduling, permissions, money, and file operations are plain code. LLMs propose; the system disposes. |
| **Local-first by default** | Personal data lives on the user's machine. Cloud is opt-in per capability. |
| **Least authority** | Every agent holds the minimum scopes needed. Nothing gets ambient access. |
| **No fake green checkmarks** | An integration is "connected" only after a live, verified call. |
| **Explainable metrics** | No "productivity score" without a published formula and its inputs. |
| **Boring reliability over clever demos** | Idempotency, retries, timeouts, and audit logs beat agentic theatre. |

## 4. Target user

Primary: a technically ambitious student/early-career engineer (Windows 11 + WSL2 + VS Code + GitHub + Docker, learning DevOps and AI engineering) who is simultaneously managing academics, skills, projects, career prep, health, finances, and relationships.

Secondary (design target, not build target): any single power user who wants a private, self-hosted life OS.

## 5. What NEXORA is not

- Not a medical device. It tracks and reminds; it never diagnoses or prescribes.
- Not a financial institution. It records and budgets; it never moves money.
- Not a social bot. It drafts; a human sends.
- Not a 20-model agent swarm. It is one orchestrator with 20 capability packs.
- Not a cloud SaaS by default. It is a personal system you can run on a laptop.

## 6. The five experiences that define success

1. **Morning brief** — "Here is your day, the 3 things that actually matter, and what slipped." Generated in under 3 seconds from local data.
2. **Ask anything about my life** — "When did I last study Chapter 7, and how did I score on the related quiz?" Answered with citations to memory records.
3. **Do the boring thing** — "Draft my weekly report and file it." Executed through an approval gate, with a diff of what changed.
4. **Catch what I'd miss** — Deadline conflicts, idle projects, subscription creep, habit collapse — surfaced proactively, with the rule that fired.
5. **Trust the log** — Every autonomous action is reconstructable: what was requested, what was planned, what was approved, what executed, what changed.

## 7. Success metrics (honest, measurable)

| Metric | Target | How measured |
|--------|--------|--------------|
| Memory retrieval precision@5 | ≥ 0.85 on a 100-query golden set | `tests/eval/memory_precision.py` |
| Chat first-token latency (cloud) | < 1.5 s p50 | Server timing histogram |
| Daily brief generation | < 3 s p95, zero LLM calls when data-only | Benchmark test |
| Unauthorized action attempts blocked | 100% | Authz test matrix |
| Audit coverage of mutating endpoints | 100% | Test asserts audit row per mutation |
| Data loss on crash | 0 committed records | Postgres durability + backup drill |
| Cost per active day | < $0.50 at default model tier | `llm_calls.cost_usd` aggregation |

## 8. Non-negotiable safety invariants

1. No external message is sent, no content published, no money moved, no file deleted, no production deploy, without an explicit, logged human approval at **L5**.
2. AI-inferred facts enter memory as `unverified` and never silently become `confirmed`.
3. Health and financial records are encrypted at rest and access-logged.
4. The local control agent only ever makes **outbound** connections; no inbound port is exposed.
5. An emergency stop halts all queued and running autonomous jobs within one scheduler tick.

## 9. Long-term trajectory

| Horizon | State |
|---------|-------|
| v0.1 (MVP) | Local web dashboard, auth, memory, tasks, calendar, AI chat with tools, daily brief |
| v0.5 | All 15 life modules, reporting engine, proactive monitors, approval workflows |
| v1.0 | Local computer-control agent, integrations (GitHub, calendar, Telegram), hardening |
| v1.5 | Mobile/PWA, voice, multi-device sync via encrypted relay |
| v2.0 | Plugin SDK, community capability packs, optional multi-user household mode |
