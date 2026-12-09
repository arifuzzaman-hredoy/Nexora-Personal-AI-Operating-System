"""Test configuration and fixtures.

Tests run against a real PostgreSQL database (``nexora_test``) because JSONB,
timestamptz, and pgvector behaviour cannot be faithfully reproduced elsewhere.
Migrations are executed by Alembic exactly as in production.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = API_ROOT.parent.parent


def _load_env_file() -> dict[str, str]:
    values: dict[str, str] = {}
    env_path = REPO_ROOT / ".env"
    if not env_path.is_file():
        return values
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def _configure_environment() -> str:
    """Populate env before app imports; return the test database URL."""
    file_values = _load_env_file()
    for key, value in file_values.items():
        os.environ.setdefault(key, value)

    os.environ["NEXORA_ENV"] = "test"
    # Tests must never hit live STT/TTS even if the developer's .env has keys.
    os.environ["VOICE_PROVIDER_MODE"] = "fake"
    os.environ.setdefault("LOG_LEVEL", "WARNING")

    base_url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    if not base_url:
        raise RuntimeError("DATABASE_URL is not configured; run scripts/setup_postgres_wsl.sh")
    prefix, sep, database = base_url.rpartition("/")
    if not sep or not database:
        raise RuntimeError(f"could not parse the database name from {base_url!r}")
    test_database = database if database.endswith("_test") else f"{database}_test"
    test_url = f"{prefix}/{test_database}"
    os.environ["DATABASE_URL"] = test_url
    return test_url


TEST_DATABASE_URL = _configure_environment()

# Import app modules only after the environment is final.
from app.core.rate_limit import limiter  # noqa: E402
from app.db.session import get_engine  # noqa: E402
from app.main import app  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

OWNER_EMAIL = "owner@nexora.app"
OWNER_PASSWORD = "correct-horse-battery-staple"


def _run_migrations() -> None:
    env = os.environ.copy()
    env["DATABASE_URL"] = TEST_DATABASE_URL
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=API_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"alembic upgrade failed\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )


@pytest.fixture(scope="session")
def migrated_database() -> None:
    _run_migrations()


def _extra_tables() -> str:
    """Phase 4/5 per-domain + workflow + integration + notification tables."""
    import app.models  # noqa: F401 - register metadata
    from app.db.base import Base

    schemas = {"life", "integrations", "computer", "workflow", "proactive", "notifications"}
    tables = sorted(
        f"{table.schema}.{table.name}"
        for table in Base.metadata.tables.values()
        if table.schema in schemas
    )
    if not tables:
        return ""
    return ", " + ", ".join(tables) + " "


async def _truncate_core_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.execute(
            text(
                # AI tables that hold user data are cleared explicitly. The
                # provider/model/tool catalogue rows are seeded by migration and
                # intentionally survive, so they are never truncated.
                "TRUNCATE core.users, core.sessions, core.user_settings, core.audit_log, "
                "ai.conversations, ai.messages, ai.agent_runs, ai.agent_steps, "
                "ai.llm_calls, ai.usage_daily, ai.action_proposals, ai.approvals, "
                "ai.tool_executions, ai.tool_definitions, "
                "memory.memory_items, memory.memory_versions, memory.memory_links, "
                "memory.memory_conflicts, memory.documents, memory.document_chunks "
                + _extra_tables()
                + "RESTART IDENTITY CASCADE"
            )
        )
        await conn.execute(text("DELETE FROM ai.providers WHERE name = 'embedding_config'"))
        await conn.execute(
            text(
                "UPDATE ai.providers SET api_key_enc = NULL, base_url = NULL, "
                "notes = NULL, is_enabled = (name = 'fake'), health_status = 'unknown'"
            )
        )


@pytest.fixture
async def clean_database(migrated_database: None) -> AsyncIterator[None]:
    # Clear before the test as well: a manual run of the API (or the smoke
    # script) may have left an owner account behind, which would turn the
    # bootstrap call into a 409.
    limiter.reset()
    await _truncate_core_tables()
    yield
    limiter.reset()


@pytest.fixture
async def client(clean_database: None) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture
async def owner(client: AsyncClient) -> dict[str, object]:
    """Bootstrap the owner account and return session context."""
    response = await client.post(
        "/api/v1/auth/bootstrap",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return {
        "user": body["user"],
        "csrf": body["csrf_token"],
        "headers": {"X-CSRF-Token": body["csrf_token"]},
    }


@pytest.fixture
async def db(clean_database: None):
    from app.db.session import get_session_factory

    factory = get_session_factory()
    async with factory() as session:
        yield session
