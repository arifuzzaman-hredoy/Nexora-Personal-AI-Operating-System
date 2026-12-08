# NEXORA — Phase 6 Backup & Recovery

**Date:** 2026-12-09 · **Status:** backup `COMPLETE`+verified; full restore drill `BLOCKED (CREATEDB permission)` with archive-integrity drill verified instead

## Scripts

- `scripts/backup_postgres.py` — `pg_dump -Fc` → optional-but-default **AES-256-GCM**
  encryption (PBKDF2-HMAC-SHA256, 600k iterations, per-backup salt+nonce, `NXBK1` header)
  with passphrase from `NEXORA_BACKUP_PASSPHRASE`; writes `<dump>.enc` + SHA-256 manifest
  JSON (database, masked host, alembic version, sizes/hashes, encryption meta).
  Refuses plaintext unless `--no-encrypt` is explicit. Never deletes anything.
  Output defaults to `data/backups/` (gitignored).
- `scripts/restore_postgres.py` — decrypts if needed, creates the target **only if** its
  name ends `_drill` or `_restore` (anything else refused: real DBs are untouchable),
  `pg_restore --clean --if-exists`, then verifies alembic version + row counts.

Passphrase custody is on the owner (password manager / secret store). **A backup whose
passphrase is lost is unrecoverable by design** — during the Phase 6 drill an early
test backup was discarded for exactly this reason and re-done in one session; production
backups must be made with a stored passphrase.

## Drill evidence (2026-12-09, this machine)

1. Encrypted backup of `nexora`: **created** (437,753 bytes stored; manifest
   `alembic_version=0006_phase6_platform`, `encrypted=true`).
2. Decrypt with the same-session passphrase → **OK** (437,704 bytes plaintext dump).
3. `pg_restore --list` on the decrypted archive → **parses, 939 TOC entries**.
4. Stored-file SHA-256 (`cb7be17e…71f6`) **matches** manifest `stored_sha256`.
5. Full restore into `nexora_drill` → **BLOCKED**: app role `nexora` has
   `rolsuper=false, rolcreatedb=false` (verified) and no sudo/admin credential is
   available to the agent. Remediation (db admin, one line):
   `ALTER ROLE nexora CREATEDB;` (local dev only), run the drill, then revoke.
   The restore script prints this hint automatically on that failure.

The drill artifacts (ephemeral-passphrase backup) were deleted after verification;
`data/backups/` is empty and gitignored. No pre-existing backups were touched.
Neon note: Neon provides point-in-time restore on paid tiers; free tier retains ~24h —
the scripts above remain the portable path for both local and Neon sources.

## Retention & operations

- Schedule (ownercron/systemd timer): weekly `backup_postgres.py`, keep ≥4 weekly +
  pre-migration backups; prune only manually after a verified restore.
- Before any migration/cutover: fresh backup + manifest recorded in the release notes.
- Config backup = repo `.env.example` + these docs (real `.env` values live in the
  secret store). Disaster recovery runbook: restore DB → `alembic check` → bring up
  API/web → `/system/readiness` → login smoke (see deployment guide).
