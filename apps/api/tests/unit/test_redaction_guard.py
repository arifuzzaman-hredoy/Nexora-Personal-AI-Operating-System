"""Regression tests for the Mission 16.1 clipboard/secret-exposure incident.

Guards:
* Free-form text containing secret assignments is redacted before logging.
* Connection-URL credentials are masked.
* The shipped Local Agent never touches the clipboard.
"""

from __future__ import annotations

from pathlib import Path

from app.core.logging import REDACTED, redact

AGENT_SOURCE = (
    Path(__file__).resolve().parents[4] / "apps" / "local-agent" / "nexora_agent.py"
)


def test_env_assignment_is_masked_but_name_kept() -> None:
    masked = redact("CLOUDINARY_API_SECRET=super-secret-value")
    assert masked == f"CLOUDINARY_API_SECRET={REDACTED}"
    assert "super-secret-value" not in masked


def test_multiline_env_blob_masks_every_secret_name() -> None:
    blob = (
        "LOG_LEVEL=INFO\n"
        "GROQ_API_KEY=gsk_example_value_123\n"
        "TELEGRAM_BOT_TOKEN=123456:example\n"
        "POSTGRES_PASSWORD=hunter2-example\n"
        "AI_FREE_ONLY=true\n"
    )
    masked = redact(blob)
    for raw in ("gsk_example_value_123", "123456:example", "hunter2-example"):
        assert raw not in masked
    # Non-secret configuration stays readable.
    assert "LOG_LEVEL=INFO" in masked
    assert "AI_FREE_ONLY=true" in masked
    # Variable names are preserved for the incident checklist.
    assert "GROQ_API_KEY=" in masked
    assert "TELEGRAM_BOT_TOKEN=" in masked


def test_database_url_credentials_are_masked() -> None:
    masked = redact("postgresql+psycopg://nexora:topsecret@127.0.0.1:5432/nexora")
    assert "topsecret" not in masked
    assert "127.0.0.1:5432/nexora" in masked


def test_credential_shaped_values_are_fully_redacted() -> None:
    assert redact("sk-" + "a" * 24) == REDACTED


def test_dict_keys_still_redacted() -> None:
    out = redact({"token": "abc", "note": "hello"})
    assert out == {"token": REDACTED, "note": "hello"}


def test_local_agent_never_reads_or_writes_clipboard() -> None:
    source = AGENT_SOURCE.read_text(encoding="utf-8").lower()
    for forbidden in ("get-clipboard", "set-clipboard", "clipboard"):
        assert forbidden not in source, f"Local Agent must not use the clipboard ({forbidden})"
