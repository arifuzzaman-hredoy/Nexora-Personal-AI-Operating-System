#!/usr/bin/env python3
"""Restore a NEXORA backup into a THROWAWAY database (Phase 6 safety drill).

Usage:
    python3 scripts/restore_postgres.py --input data/backups/<file>.dump.enc \
        --target-database nexora_drill [--passphrase-env NEXORA_BACKUP_PASSPHRASE]

Safety rules (non-negotiable):
- Target database name MUST end with ``_drill`` or ``_restore``. Restoring
  into ``nexora``/``nexora_test``/anything else is refused.
- The existing local/production databases are never touched.
- Decrypts AES-256-GCM backups (backup_postgres.py format) when needed.
After restore, the script verifies the alembic version + a memory count and
prints a summary. Dropping the drill database afterwards is an explicit,
separate operator action (documented in PHASE6_BACKUP_RECOVERY.md).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup_postgres import PBKDF2_ITERATIONS, libpq_env, load_database_url


def decrypt_bytes(blob: bytes, passphrase: str) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    if not blob.startswith(b"NXBK1"):
        raise ValueError("input is not an encrypted NEXORA backup (missing NXBK1 header)")
    salt = blob[5:21]
    nonce = blob[21:33]
    ciphertext = blob[33:]
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=PBKDF2_ITERATIONS)
    key = kdf.derive(passphrase.encode())
    return AESGCM(key).decrypt(nonce, ciphertext, b"nexora-backup-v1")


def run(cmd: list[str], env: dict[str, str], **kwargs) -> subprocess.CompletedProcess:
    check = kwargs.pop("check", False)
    return subprocess.run(
        cmd, env=env, check=check, capture_output=True, text=True, **kwargs
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="backup .dump or .dump.enc file")
    parser.add_argument("--target-database", required=True)
    parser.add_argument("--passphrase-env", default="NEXORA_BACKUP_PASSPHRASE")
    args = parser.parse_args()

    target = args.target_database
    if not target.endswith(("_drill", "_restore")):
        print(
            f"REFUSED: target {target!r} must end with _drill or _restore. "
            "Restore drills never touch real databases.",
            file=sys.stderr,
        )
        return 2

    source = Path(args.input)
    if not source.exists():
        print(f"backup file not found: {source}", file=sys.stderr)
        return 1

    url = load_database_url()
    env, _host = libpq_env(url)

    # Prepare a plaintext temp dump if encrypted.
    dump_path = source
    temp_dir: tempfile.TemporaryDirectory | None = None
    if source.name.endswith(".enc") or source.read_bytes()[:5] == b"NXBK1":
        passphrase = os.environ.get(args.passphrase_env, "")
        if not passphrase:
            print(f"set {args.passphrase_env} to decrypt the backup", file=sys.stderr)
            return 2
        temp_dir = tempfile.TemporaryDirectory(prefix="nexora-restore-")
        dump_path = Path(temp_dir.name) / "restore.dump"
        dump_path.write_bytes(decrypt_bytes(source.read_bytes(), passphrase))
        print("decrypted backup in memory-safe temp dir")

    try:
        env_admin = dict(env, PGDATABASE="postgres")
        exists = run(["psql", "-Atc", f"SELECT 1 FROM pg_database WHERE datname='{target}'"], env_admin)
        if exists.stdout.strip() != "1":
            created = run(["createdb", target], env_admin)
            if created.returncode != 0:
                print("createdb failed:", created.stderr.strip()[-500:], file=sys.stderr)
                print(
                    "Hint: the app role usually lacks CREATEDB. A database admin can run "
                    "`ALTER ROLE nexora CREATEDB;` (local dev only), or run this drill "
                    "as the postgres superuser, then revoke CREATEDB afterwards."
                )
                return 1
            print(f"created throwaway database {target}")
        env_target = dict(env, PGDATABASE=target)
        restored = run(
            ["pg_restore", "--clean", "--if-exists", "--no-owner", "--no-acl", "-d", target, str(dump_path)],
            env_target,
        )
        # pg_restore exits 1 on warnings (e.g. missing objects on --clean first run);
        # verify by querying instead of trusting the exit code alone.
        ver = run(["psql", "-Atc", "SELECT version_num FROM alembic_version LIMIT 1"], env_target)
        mem = run(["psql", "-Atc", "SELECT count(*) FROM memory.memory_items"], env_target)
        users = run(["psql", "-Atc", "SELECT count(*) FROM core.users"], env_target)
        print(f"pg_restore_rc={restored.returncode}")
        print(f"target={target}")
        print(f"alembic_version={ver.stdout.strip() or 'unknown'}")
        print(f"memory_items={mem.stdout.strip() or 'unknown'}")
        print(f"users={users.stdout.strip() or 'unknown'}")
        if ver.returncode != 0 or mem.returncode != 0:
            print("restore verification FAILED (schema or data unreadable)", file=sys.stderr)
            print((ver.stderr + mem.stderr).strip()[-500:], file=sys.stderr)
            return 1
        print("restore drill OK — throwaway database verified; drop it with:")
        print(f"  psql -c \"DROP DATABASE {target}\"  (explicit operator action)")
        return 0
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
