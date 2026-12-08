#!/usr/bin/env python3
"""Export the FastAPI OpenAPI schema to ``packages/contracts/openapi.json``.

The checked-in contract is the source of truth for generated clients and for
catching accidental API breakage in review. Run this after changing any route or
schema:

    python scripts/export_openapi.py           # write the contract
    python scripts/export_openapi.py --check   # fail if the contract is stale

The script synthesises harmless placeholder environment values when ``.env`` is
absent, so drift checks work in CI without secrets or a database connection.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API_ROOT = ROOT / "apps" / "api"
CONTRACT = ROOT / "packages" / "contracts" / "openapi.json"


def _prepare_environment() -> None:
    """Provide valid placeholders before importing app configuration."""
    os.environ.setdefault("NEXORA_ENV", "test")
    os.environ.setdefault("LOG_LEVEL", "WARNING")
    os.environ.setdefault(
        "NEXORA_MASTER_KEY", base64.b64encode(b"0" * 32).decode()
    )
    os.environ.setdefault(
        "DATABASE_URL",
        "postgresql+psycopg://nexora:placeholder@127.0.0.1:5432/nexora",
    )


def build_schema() -> str:
    _prepare_environment()
    if str(API_ROOT) not in sys.path:
        sys.path.insert(0, str(API_ROOT))
    from app.main import app  # noqa: PLC0415 - import after environment setup

    schema = app.openapi()
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Export the NEXORA OpenAPI contract")
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the committed contract matches the application",
    )
    args = parser.parse_args()

    rendered = build_schema()
    if args.check:
        if not CONTRACT.is_file():
            print(f"missing contract: {CONTRACT.relative_to(ROOT)}")
            return 1
        current = CONTRACT.read_text(encoding="utf-8")
        if current != rendered:
            print(
                "OpenAPI contract is stale. Run: python scripts/export_openapi.py"
            )
            return 1
        print("OpenAPI contract is up to date.")
        return 0

    CONTRACT.parent.mkdir(parents=True, exist_ok=True)
    CONTRACT.write_text(rendered, encoding="utf-8")
    print(f"wrote {CONTRACT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
