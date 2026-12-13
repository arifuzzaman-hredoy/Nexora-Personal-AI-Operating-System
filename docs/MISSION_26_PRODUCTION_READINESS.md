# MISSION 26 — PRODUCTION READINESS (PHASE 9)

**Date:** 2026-12-10
**Scope:** migration `0009`, readiness checklist, backup/rollback. No production access was used.

---

## 1. Current migration state (verified)

| Environment | Head | How verified |
|---|---|---|
| Local development DB | `0009_agent_task_idempotency` | `alembic current`, `alembic check` → “No new upgrade operations detected.” |
| Local test DB (`nexora_test`) | `0009` via test fixture `upgrade head` | full backend suite |
| Production Neon | **`0008` per previous mission; NOT re-verified in Mission 26** | `alembic current` with `DATABASE_PRIMARY=neon` timed out; no credentials read, no production query, no production change. Owner should run `alembic current`. |

Local-only round trip executed: `downgrade 0008_computer_agent` → `upgrade head`
→ `alembic check`, all clean. The `uq_agent_tasks_user_idempotency` constraint
(`UNIQUE (user_id, idempotency_key)`) exists on local `computer.agent_tasks`.

## 2. Migration `0009_agent_task_idempotency`

**Source:** `apps/api/alembic/versions/0009_agent_task_idempotency.py`
**Revises:** `0008_computer_agent`

### Schema change

```sql
-- Before adding the constraint, clear duplicate keys on all but the earliest row.
WITH ranked AS (
    SELECT id,
           row_number() OVER (
               PARTITION BY user_id, idempotency_key
               ORDER BY created_at, id
           ) AS rn
    FROM computer.agent_tasks
    WHERE idempotency_key IS NOT NULL
)
UPDATE computer.agent_tasks AS t
SET idempotency_key = NULL
FROM ranked AS r
WHERE t.id = r.id AND r.rn > 1;

ALTER TABLE computer.agent_tasks
    ADD CONSTRAINT uq_agent_tasks_user_idempotency
    UNIQUE (user_id, idempotency_key);
```

### Review findings

| Aspect | Assessment |
|---|---|
| Data integrity | Adds a DB guarantee; duplicate `(user_id, idempotency_key)` can no longer exist. |
| Existing duplicates | Pre-cleared: later duplicates keep all execution data but their `idempotency_key` is set to `NULL`, so no task is deleted and no history is lost. Only the earliest task per `(user_id, key)` keeps retry protection. A retry of a duplicated key after upgrade would create a new task rather than return the later duplicate. |
| Backward compatibility | Application code checks `IntegrityError` and returns the existing row; tasks without a key are unaffected (Postgres treats `NULL`s as distinct). The previous app version can run against `0009` schema; it simply does not benefit from the constraint. |
| Indexes | The unique constraint adds an index on `(user_id, idempotency_key)`. |
| Application compatibility | `create_task` returns the winner on `IntegrityError`; `rate_limit` counts creations. |
| Idempotency behavior | Same-key retries return the original task; a concurrent second insert loses and re-reads the winner. Tests cover it. |
| Locks / downtime | `ALTER TABLE … ADD CONSTRAINT … UNIQUE` builds a unique index; it takes a brief `ACCESS EXCLUSIVE` lock and fails if duplicates remain. The duplicate `UPDATE` runs first. On `computer.agent_tasks`, expect a short stop-the-world while the index is built; table size in production is unknown. |
| Rollback limitations | `downgrade` drops the constraint. It does **not** restore `idempotency_key` values that were nulled during upgrade; that is not recoverable from the migration alone. Restore from backup if those keys matter. |
| Schema name | `computer.agent_tasks`. |

## 3. Migration readiness checklist

Before (owner-authorized) release:

- [ ] `alembic current` on production → confirm head `0008_computer_agent`.
- [ ] Confirm no staged repo conflicts; release contains `0009`.
- [ ] Verify production secrets unchanged.
- [ ] Run `git diff apps/api/alembic/versions/0009_agent_task_idempotency.py` review.
- [ ] **Encrypted, verified backup** taken immediately before migration
  (`scripts/backup_postgres.py`; `docs/BACKUP_AND_RECOVERY.md`; restore drill
  recommended).
- [ ] Check table size + in-flight agent tasks; pick a quiet window; pause agent
  traffic if available (`agent_paused_at`, or stop the local agent).
- [ ] Check lock timeouts; `SET lock_timeout='30s'` recommended; `SET statement_timeout`.
- [ ] Check current duplicates *count* (names/keys not required):
  ```sql
  SELECT user_id, idempotency_key, count(*)
  FROM computer.agent_tasks
  WHERE idempotency_key IS NOT NULL
  GROUP BY user_id, idempotency_key
  HAVING count(*) > 1;
  ```
  Decide which earliest-wins cleanup is acceptable.
- [ ] Run migration: `alembic upgrade head`.
- [ ] `alembic check`.

## 4. Rollback strategy

1. **Before commit point:** `alembic downgrade 0008_computer_agent` removes only
   the constraint; re-upgrade possible. No app restart strictly required.
2. **After upgrade, app errors:** roll back application code first; the schema
   change is backward compatible. `alembic downgrade 0008_computer_agent` only if
   the constraint itself must be removed.
3. **If duplicate keys were nulled:** restore the affected table from backup or
   recover keys from application logs/other sources; `downgrade` will not restore
   them.
4. **Data restore:** restore the verified backup into a fresh database, verify
   head, then re-point only with explicit owner authorization. No restore was run.

## 5. Post-migration verification

```bash
alembic current          # expect 0009_agent_task_idempotency
alembic check
```

SQL checks:

```sql
SELECT conname FROM pg_constraint
WHERE conrelid='computer.agent_tasks'::regclass
  AND conname='uq_agent_tasks_user_idempotency';

SELECT count(*) FROM (
    SELECT user_id, idempotency_key
    FROM computer.agent_tasks
    WHERE idempotency_key IS NOT NULL
    GROUP BY user_id, idempotency_key
    HAVING count(*) > 1
) d;   -- expect 0
```

Functional checks:

- Create a task with an `idempotency_key`, retry it, confirm one row + same `id`.
- Fire two concurrent same-key requests, confirm one row + one `id`.
- Create keyless tasks, confirm unaffected.
- Confirm agent tasks still claim + complete.

## 6. What was NOT done

- No production `alembic upgrade`.
- No production query, backup, restore, environment change, Vercel change or DNS change.
- No production data inspection for duplicates (query above is for the owner).
- No `git push` (Vercel Git-connected `main` would deploy); no release publish.
