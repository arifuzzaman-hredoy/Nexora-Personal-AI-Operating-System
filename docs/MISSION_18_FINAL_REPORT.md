# MISSION 18 — MEMORY & KNOWLEDGE GRAPH

**Status:** COMPLETE (core) / PARTIAL (automatic retention)
**Date:** 2026-12-10
**No commit, push or deploy.**

---

## 1. Objective

Close the memory/knowledge gaps found in the audit without duplicating the existing
memory engine: enforce expiry, expose an owner vocabulary, support portable
export/import, and provide a safe purge path. The knowledge graph was audited but
not redesigned.

---

## 2. Audit findings (before)

| Finding | Impact |
|---|---|
| `expires_at` existed but list/search/export ignored it | Expired facts could still influence answers. |
| No `GET /memory/categories` | UIs hard-coded a partial list; new categories (`identity`, `education`, `goals`, `routines`, `long_term`, `activities`) were unusable. |
| No export/import | Owner could not back up or move memory; no portability. |
| No purge | Expired rows accumulated forever. |
| `retention` field stored but never derived expiry | Retention modes were cosmetic. |
| Docs drift (`memory/reembed` vs `ai/embeddings/reembed`) | Minor documentation inconsistency. |

---

## 3. What was implemented

### 3.1 Expiry is now enforced everywhere

- `list_memories` (`app/modules/memory/service.py`) filters
  `expires_at IS NULL OR expires_at > now`.
- Hybrid `search_memory` (`search.py`) adds the same predicate to every retrieval
  path, so expired items never reach prompts, search results or citations.
- Export uses the same visibility rule.

### 3.2 Category vocabulary

`GET /api/v1/memory/categories` returns categories, kinds, source types,
verification statuses, sensitivity levels, statuses, relations and retention modes.
This is a static vocabulary: it reads no owner data and infers nothing.

The canonical list now includes: `identity`, `personal`, `education`, `academic`,
`career`, `skills`, `projects`, `tasks`, `goals`, `long_term`, `routines`,
`activities`, `finance`, `health`, `relationships`, `events`, `preferences`,
`decisions`, `conversations`, `documents`, `technical`, `general`.

### 3.3 Portable export / import

- `GET /api/v1/memory/export?include_sensitive=false&limit=…`
  - owner-scoped, active, non-expired rows;
  - sensitive rows excluded unless `include_sensitive=true`;
  - returns a versioned JSON document (`version`, `exported_at`, `item_count`, `items`).
- `POST /api/v1/memory/import`
  - `dry_run` supported;
  - forces `source_type="import"` and `verification_status="unverified"` — imported
    text can never arrive pre-confirmed;
  - deduplicates against existing content and inside the payload
    (`DUPLICATE_MEMORY`);
  - per-item skip reasons; audit event with counts only.
- Web UI: **Export JSON** downloads the file; **Import JSON** reads `items`, reports
  imported/skipped counts. Sensitive values are not shown in the skip report.

### 3.4 Purge

`POST /api/v1/memory/purge-expired?limit=…` hard-deletes only this owner's expired
rows in batches (1–1000), cascades versions/links/docs, records one audit event with
a count (never content). Expired rows were already hidden, so purge is explicit
housekeeping rather than a visibility fix.

### 3.5 UI vocabulary

The memory dashboard category selector now matches the server vocabulary and
remains compatible with the generic domain pages.

---

## 4. Tests / evidence

- `tests/integration/test_memory_api.py`
  - export excludes sensitive by default, includes on request;
  - import forces `import`/`unverified`, skips duplicates, honours `dry_run`;
  - expired memories absent from list, search and export;
  - category vocabulary contains `identity`, `education`, `goals`, `routines`,
    `long_term`;
  - purge removes only expired rows and leaves live rows retrievable.
- `tests/unit/test_redaction_guard.py` still passes.
- Ruff and Mypy clean.

---

## 5. Limitations

1. `retention` (`permanent|standard|short`) does not auto-compute `expires_at`;
   callers must supply an expiry (or a future migration/backfill can map retention
   to a duration). This avoids silently deleting data.
2. Import dedupe compares normalized content against existing rows; near-duplicates
   with different wording are still accepted as separate memories (by design).
3. Sensitive import/export is plaintext JSON in the owner's browser download; the
   user must store it safely. Server-side encryption at rest still applies to
   sensitive memory rows.
4. Knowledge-graph traversal and embeddings were audited but not changed; re-embed
   endpoint documentation still needs a docs pass.
5. No automatic scheduled purge; the endpoint can be called by the owner or an
   operator cron. It is intentionally not enabled by default.

---

## 6. Files

- `apps/api/app/modules/memory/categories.py`
- `apps/api/app/modules/memory/service.py`
- `apps/api/app/modules/memory/search.py`
- `apps/api/app/api/v1/memory.py`
- `apps/api/app/api/schemas_memory.py`
- `apps/web/lib/memory.ts`
- `apps/web/components/memory/memory-dashboard.tsx`
- `apps/api/tests/integration/test_memory_api.py`
