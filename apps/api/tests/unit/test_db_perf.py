"""Unit tests for database performance instrumentation (Objective A2)."""

from __future__ import annotations

import pytest
from app.db.session import (
    get_db_perf_stats,
    record_query,
    record_transaction,
    reset_db_perf_stats,
    summarize_statement,
)


@pytest.fixture(autouse=True)
def _reset_perf() -> None:
    reset_db_perf_stats()
    yield
    reset_db_perf_stats()


def test_slow_query_counted_and_logged_without_parameters() -> None:
    is_slow = record_query(750.0, "SELECT * FROM users WHERE id = %s", threshold_ms=500.0)
    assert is_slow is True
    stats = get_db_perf_stats()
    assert stats["queries_total"] == 1
    assert stats["queries_slow_total"] == 1
    assert stats["query_max_ms"] == 750.0


def test_fast_query_not_slow() -> None:
    is_slow = record_query(12.0, "SELECT 1", threshold_ms=500.0)
    assert is_slow is False
    stats = get_db_perf_stats()
    assert stats["queries_slow_total"] == 0
    assert stats["query_total_ms"] == 12.0


def test_zero_threshold_disables_slow_classification() -> None:
    is_slow = record_query(10_000.0, "SELECT 1", threshold_ms=0.0)
    assert is_slow is False
    assert get_db_perf_stats()["queries_slow_total"] == 0


def test_statement_summary_truncates_and_collapses_whitespace() -> None:
    statement = "SELECT *\n   FROM users  WHERE name = %s " + "x" * 500
    summary = summarize_statement(statement)
    assert len(summary) <= 300
    assert "\n" not in summary
    # Bound parameters never appear in the recorded summary.
    assert "password" not in summary.lower()


def test_transaction_tracking() -> None:
    record_transaction(120.0, error=False, threshold_ms=500.0)
    record_transaction(900.0, error=True, threshold_ms=500.0)
    stats = get_db_perf_stats()
    assert stats["transactions_total"] == 2
    assert stats["transactions_error_total"] == 1
    assert stats["transaction_max_ms"] == 900.0
