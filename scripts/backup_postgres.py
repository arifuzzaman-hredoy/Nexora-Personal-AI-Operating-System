#!/usr/bin/env python3
"""Encrypted PostgreSQL backup for NEXORA (Phase 6).

Usage (from repo root, WSL where pg_dump lives):
    python3 scripts/backup_postgres.py [--output-dir data/backups] [--no-encrypt]

Reads DATABASE_URL from the repo .env (never printed). Produces a pg_dump
custom-format archive, optionally AES-256-GCM encrypted with a passphrase
from NEXORA_BACKUP_PASSPHRASE (PBKDF2, random salt per backup), plus a
SHA-256 manifest JSON. Backups are never deleted by this script — retention
is an explicit operator decision (see docs/PHASE6_BACKUP_RECOVERY.md).

Store backups on encrypted media; a dump contains account metadata and
ciphertext columns, so treat it as sensitive even when encrypted.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
PBKDF2_ITERATIONS = 600_000


def load_database_url() -> str:
    # An explicit environment value wins (lets operators target Neon/another
    # deployment without editing .env); otherwise read the repo .env.
    override = os.environ.get("DATABASE_URL")
    if override:
        return override
    env_path = REPO_ROOT / ".env"
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("DATABASE_URL="):
            return stripped.partition("=")[2].strip().strip('"').strip("'")
    raise RuntimeError("DATABASE_URL not found in repo .env")


def libpq_env(url: str) -> tuple[dict[str, str], str]:
    parsed = urlparse(url.replace("postgresql+psycopg://", "postgresql://", 1))
    env = dict(os.environ)
    env["PGHOST"] = parsed.hostname or "127.0.0.1"
    env["PGPORT"] = str(parsed.port or 5432)
    env["PGUSER"] = unquote(parsed.username or "postgres")
    env["PGPASSWORD"] = unquote(parsed.password or "")
    database = (parsed.path or "/postgres").lstrip("/")
    host_display = f"{env['PGHOST']}:{env['PGPORT']}/{database}"
    return env, host_display


def encrypt_bytes(data: bytes, passphrase: str) -> tuple[bytes, dict]:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    salt = os.urandom(16)
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=PBKDF2_ITERATIONS)
    key = kdf.derive(passphrase.encode())
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, data, b"nexora-backup-v1")
    blob = b"NXBK1" + salt + nonce + ciphertext
    meta = {
        "format": "nexora-backup-v1",
        "cipher": "AES-256-GCM",
        "kdf": "PBKDF2-HMAC-SHA256",
        "iterations": PBKDF2_ITERATIONS,
        "salt_b64": base64.b64encode(salt).decode(),
    }
    return blob, meta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default=str(REPO_ROOT / "data" / "backups"))
    parser.add_argument("--no-encrypt", action="store_true", help="write plaintext dump (not recommended)")
    args = parser.parse_args()

    url = load_database_url()
    env, host_display = libpq_env(url)
    database = env.get("PGDATABASE") or urlparse(url.replace("postgresql+psycopg://", "postgresql://", 1)).path.lstrip("/")
    env["PGDATABASE"] = database

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dump_name = f"nexora-{database}-{stamp}.dump"
    dump_path = out_dir / dump_name

    print(f"backing up {host_display} ...")
    result = subprocess.run(
        ["pg_dump", "-Fc", "--no-owner", "--no-acl", "-f", str(dump_path)],
        env=env, check=False, capture_output=True, text=True,
    )
    if result.returncode != 0:
        print("pg_dump failed:", result.stderr.strip()[-500:], file=sys.stderr)
        return 1
    raw = dump_path.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()

    # Record the alembic version inside the dump's database for restore checks.
    alembic_version = None
    ver = subprocess.run(
        ["psql", "-Atc", "SELECT version_num FROM alembic_version LIMIT 1"],
        env=env, check=False, capture_output=True, text=True,
    )
    if ver.returncode == 0 and ver.stdout.strip():
        alembic_version = ver.stdout.strip()

    final_path = dump_path
    encryption_meta: dict | None = None
    if not args.no_encrypt:
        passphrase = os.environ.get("NEXORA_BACKUP_PASSPHRASE", "")
        if not passphrase:
            print(
                "Refusing plaintext by default: set NEXORA_BACKUP_PASSPHRASE "
                "(or pass --no-encrypt explicitly).",
                file=sys.stderr,
            )
            dump_path.unlink(missing_ok=True)
            return 2
        blob, encryption_meta = encrypt_bytes(raw, passphrase)
        final_path = out_dir / (dump_name + ".enc")
        final_path.write_bytes(blob)
        dump_path.unlink()

    final_sha = hashlib.sha256(final_path.read_bytes()).hexdigest()
    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "database": database,
        "host": host_display,
        "alembic_version": alembic_version,
        "dump_file": final_path.name,
        "dump_sha256": sha256,
        "stored_sha256": final_sha,
        "size_bytes": final_path.stat().st_size,
        "encrypted": encryption_meta is not None,
        "encryption": encryption_meta,
    }
    manifest_path = out_dir / (final_path.name + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"backup={final_path}")
    print(f"manifest={manifest_path}")
    print(f"size_bytes={manifest['size_bytes']} encrypted={manifest['encrypted']} alembic={alembic_version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
