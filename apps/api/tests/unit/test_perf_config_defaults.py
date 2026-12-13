"""Performance audit regression checks: conservative pool + provider timeouts."""

from __future__ import annotations

from app.core.config import Settings


def test_db_pool_defaults_are_conservative_for_persistent_server() -> None:
    fields = Settings.model_fields
    assert fields["db_pool_mode"].default == "pool"
    assert fields["db_pool_size"].default == 3
    assert fields["db_max_overflow"].default == 5


def test_ai_request_timeout_default_is_tight() -> None:
    # A hung free provider must fail over in seconds, not stall for a minute.
    assert Settings.model_fields["ai_request_timeout_seconds"].default == 35.0
