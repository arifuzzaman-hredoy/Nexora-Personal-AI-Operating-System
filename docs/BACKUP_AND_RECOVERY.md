# Backup and Recovery — Current Runbook

**Date:** 2026-12-09 · Scripts: `scripts/backup_postgres.py`,
`scripts/restore_postgres.py` · Prior drill evidence:
`docs/PHASE6_BACKUP_RECOVERY.md`

## What exists

- **Backup:** `pg_dump` custom-format archive of the database named by
  `DATABASE_URL` in the repo `.env` (local by default), optionally
  AES-256-GCM encrypted (`NEXORA_BACKUP_PASSPHRASE`, PBKDF2 600k iterations,
  random salt), plus a JSON manifest (SHA-256 of dump + stored bytes,
  size, Alembic version, timestamp). Backups are never auto-deleted;
  retention is an explicit operator decision. Store on encrypted media —
  a dump contains account metadata and ciphertext columns.
- **Restore:** throwaway-target-only restore script (refuses to overwrite a
  non-empty target without the documented explicit flags) — read its
  `--help` before any use. Restores are rehearsed against scratch databases,
  never directly over production.

## Drill performed this mission (2026-12-09, local DB, non-destructive)

```text
python3 scripts/backup_postgres.py --no-encrypt --output-dir <temp-drill-dir>
→ dump 455,514 bytes, manifest alembic=0007_telegram_processed_updates
→ SHA-256(manifest.stored_sha256) == SHA-256(dump)  ✅
→ pg_restore --list parses archive (933 TOC entries, exit 0) ✅
→ drill files deleted after verification ✅
```

The encrypted path (with passphrase) was drill-verified in Phase 6; the
unencrypted drill above verifies dump + manifest integrity end-to-end.

## Practical recovery procedure (current infrastructure)

1. **Code rollback (most incidents):** `git revert <bad-commit>` + push →
   Vercel redeploys previous build. Additive migrations (e.g. `0007`) are
   safe to leave in place for older code.
2. **Database recovery:** create the backup first (above), then restore into
   a **scratch** Neon branch/database, verify (`/api/v1/system/readiness`
   against it via a preview env), and only then repoint
   `DATABASE_PRIMARY`/`NEON_DATABASE_URL` — never restore over production
   blindly. Neon also provides point-in-time restore in its console as a
   second path.
3. **Migration safety:** migrations are additive-only by convention here;
   run `alembic upgrade head` + `alembic check` in CI before deploy;
   downgrade only with explicit owner approval (`0007` downgrade drops only
   the Telegram ledger table).
4. **Audit preservation:** the hash-chained `audit_log` lives in the same
   database and is included in dumps; dumps must be retained per the
   owner's retention decision (no auto-deletion anywhere in tooling).

## Retention guidance (owner decision)

Keep at least the last known-good backup per release plus one pre-migration
backup before each schema change, on encrypted media outside the repo.
Never commit dumps or manifests containing connection details
(`scripts/` writes manifests with host/database names — treat as sensitive).
