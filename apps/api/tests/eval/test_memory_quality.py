"""Automated retrieval quality & security gate over the golden memory dataset."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.modules.users.service import get_by_email

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from eval_memory import evaluate_session  # noqa: E402

pytestmark = pytest.mark.integration


async def test_memory_retrieval_quality_and_security_gates(db, owner: dict) -> None:
    user = await get_by_email(db, "owner@nexora.app")
    assert user is not None
    report = await evaluate_session(db, user=user, settings=get_settings())
    assert report.precision_at_5 >= 0.85, f"precision@5={report.precision_at_5}"
    assert report.recall_at_10 >= 0.80, f"recall@10={report.recall_at_10}"
    assert report.sensitive_leaks == 0
    assert report.cross_domain_leaks == 0
    assert report.cross_domain_denied is True
    assert report.conflict_detected is True
    assert report.confirmed_outranks_disputed is True
    assert report.token_budget_respected is True
    assert report.provenance_preserved is True
    assert report.passed is True
