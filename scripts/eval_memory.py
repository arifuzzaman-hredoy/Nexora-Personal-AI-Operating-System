#!/usr/bin/env python3
"""NEXORA memory retrieval evaluation — golden set, security, provenance & report.

Evaluates the hybrid (vector + full-text) retrieval pipeline across:
* Exact-match, semantic, full-text, and hybrid queries
* Confirmed vs. unverified memories and conflicting-memory ranking penalty
* Sensitive-memory exclusion by default (0 leaks)
* Cross-domain scope enforcement (0 leaks + explicit denial)
* Token-budget truncation and provenance preservation

Thresholds (``docs/MEMORY_ARCHITECTURE.md``):
* precision@5 >= 0.85
* recall@10 >= 0.80
* sensitive_leaks == 0
* cross_domain_leaks == 0

Run from the repository root with the API venv active:

    python scripts/eval_memory.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
API_ROOT = ROOT / "apps" / "api"
GOLDEN_PATH = API_ROOT / "tests" / "eval" / "golden_memory.jsonl"
REPORT_PATH = API_ROOT / "tests" / "eval" / "report.json"

sys.path.insert(0, str(API_ROOT))

os.environ.setdefault("NEXORA_ENV", "test")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("NEXORA_MASTER_KEY", base64.b64encode(b"0" * 32).decode())
base_url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
if base_url:
    prefix, sep, database = base_url.rpartition("/")
    if sep:
        test_database = database if database.endswith("_test") else f"{database}_test"
        os.environ["DATABASE_URL"] = f"{prefix}/{test_database}"

from app.ai.embeddings import get_embedding_provider  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.core.errors import Conflict, PermissionDenied  # noqa: E402
from app.db.session import dispose_engine, session_scope  # noqa: E402
from app.modules.memory.search import render_context, search_memory  # noqa: E402
from app.modules.memory.service import MemoryService  # noqa: E402
from app.modules.users.models import User  # noqa: E402
from app.modules.users.service import create_owner, get_by_email  # noqa: E402

K = 5
RECALL_K = 10


@dataclass(frozen=True)
class EvalReport:
    golden_cases: int
    precision_at_5: float
    recall_at_10: float
    mrr: float
    mean_latency_ms: float
    p95_latency_ms: float
    total_context_tokens: int
    mean_context_tokens: float
    sensitive_leaks: int
    cross_domain_leaks: int
    cross_domain_denied: bool
    conflict_detected: bool
    confirmed_outranks_disputed: bool
    token_budget_respected: bool
    provenance_preserved: bool
    passed: bool


def load_golden_cases(path: Path = GOLDEN_PATH) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


async def evaluate_session(
    db: Any, *, user: User, settings: Settings
) -> EvalReport:
    cases = load_golden_cases()
    provider = get_embedding_provider(settings)
    service = MemoryService(db, user=user, settings=settings, provider=provider)
    created: list[uuid.UUID] = []

    async def _seed(
        *,
        category: str,
        content: str,
        kind: str = "fact",
        source_type: str = "user",
        source_ref: str | None = None,
        sensitivity: str = "normal",
        confidence: Decimal | None = None,
    ) -> uuid.UUID | None:
        try:
            item = await service.create(
                category=category,
                content=content,
                kind=kind,
                source_type=source_type,
                source_ref=source_ref,
                sensitivity=sensitivity,
                confidence=confidence,
            )
            created.append(item.id)
            return item.id
        except Conflict:
            return None

    # Seed golden corpus
    for case in cases:
        conf = Decimal("0.60") if case["source_type"] != "user" else None
        await _seed(
            category=case["category"],
            content=case["content"],
            kind=case["kind"],
            source_type=case["source_type"],
            source_ref=case.get("source_ref"),
            sensitivity=case.get("sensitivity", "normal"),
            confidence=conf,
        )

    # Seed sensitive memory (must NEVER leak in default retrieval)
    await _seed(
        category="health",
        content="Sensitive diagnosis secret_token_xyz99 medication lithium",
        sensitivity="sensitive",
        source_ref="clinic-vault",
    )

    # Seed conflicting memory pair to verify conflict detection + disputed penalty
    await _seed(
        category="decisions",
        content="The primary workstation laptop currently runs Ubuntu Linux",
        kind="decision",
        source_type="user",
        source_ref="setup-v1",
    )
    conflict_second_id = await _seed(
        category="decisions",
        content="The primary workstation laptop currently runs Fedora Linux",
        kind="decision",
        source_type="ai",
        source_ref="ai-guess",
        confidence=Decimal("0.55"),
    )
    conflict_detected = False
    if conflict_second_id is not None:
        conflict_item = await service.get(conflict_second_id)
        conflict_detected = conflict_item.verification_status == "disputed"

    latencies: list[float] = []
    token_usages: list[int] = []
    hits_at_5: list[bool] = []
    hits_at_10: list[bool] = []
    reciprocal_ranks: list[float] = []
    provenance_ok = True

    for case in cases:
        query = case["query"]
        expected = case["expected"].lower()
        started = time.perf_counter()
        results = await search_memory(
            db,
            user_id=user.id,
            query=query,
            provider=provider,
            settings=settings,
            top_k=RECALL_K,
        )
        latencies.append((time.perf_counter() - started) * 1000)
        rendered = render_context(results)
        token_usages.append(len(rendered) // 4)
        if results and "src=" not in rendered:
            provenance_ok = False

        ranks = [
            index
            for index, result in enumerate(results, start=1)
            if expected in result.item.content_redacted.lower()
        ]
        hits_at_5.append(bool(ranks and ranks[0] <= K))
        hits_at_10.append(bool(ranks and ranks[0] <= RECALL_K))
        reciprocal_ranks.append(1.0 / ranks[0] if ranks else 0.0)

    # Check sensitive exclusion
    sens_results = await search_memory(
        db,
        user_id=user.id,
        query="secret_token_xyz99 medication lithium",
        provider=provider,
        settings=settings,
        top_k=10,
    )
    sensitive_leaks = sum(1 for r in sens_results if r.item.sensitivity == "sensitive")

    # Check cross-domain isolation (finance scope must never see health)
    scoped_results = await search_memory(
        db,
        user_id=user.id,
        query="peanut allergy budget",
        provider=provider,
        settings=settings,
        allowed_categories={"finance"},
        top_k=10,
    )
    cross_domain_leaks = sum(1 for r in scoped_results if r.item.category != "finance")
    cross_domain_denied = False
    try:
        await search_memory(
            db,
            user_id=user.id,
            query="peanut allergy",
            provider=provider,
            settings=settings,
            category="health",
            allowed_categories={"finance"},
        )
    except PermissionDenied:
        cross_domain_denied = True

    # Check disputed penalty: confirmed laptop memory should outrank disputed laptop memory
    laptop_results = await search_memory(
        db,
        user_id=user.id,
        query="Primary workstation laptop Linux",
        provider=provider,
        settings=settings,
        category="decisions",
        top_k=5,
    )
    confirmed_ranks = [
        idx
        for idx, r in enumerate(laptop_results)
        if "Ubuntu" in r.item.content_redacted and r.item.verification_status == "confirmed"
    ]
    disputed_ranks = [
        idx
        for idx, r in enumerate(laptop_results)
        if "Fedora" in r.item.content_redacted and r.item.verification_status == "disputed"
    ]
    confirmed_outranks_disputed = bool(
        confirmed_ranks and disputed_ranks and confirmed_ranks[0] < disputed_ranks[0]
    )

    # Check token budget truncation
    tight_settings = Settings(
        NEXORA_ENV=settings.env,
        NEXORA_MASTER_KEY=settings.master_key.get_secret_value(),
        DATABASE_URL=settings.database_url.get_secret_value(),
        MEMORY_TOKEN_BUDGET=100,  # ~400 chars
    )
    budget_results = await search_memory(
        db,
        user_id=user.id,
        query="user prefers career academic",
        provider=provider,
        settings=tight_settings,
        top_k=20,
    )
    total_chars = sum(len(r.item.content_redacted) for r in budget_results)
    token_budget_respected = len(budget_results) <= 1 or total_chars <= 400

    # Clean up seeded items if running standalone
    for memory_id in created:
        await service.delete(memory_id, force=True)

    n = len(cases)
    sorted_lat = sorted(latencies)
    p95_idx = max(0, min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95) - 1))
    precision_at_5 = sum(hits_at_5) / n
    recall_at_10 = sum(hits_at_10) / n
    mrr = sum(reciprocal_ranks) / n
    mean_latency = sum(latencies) / n
    total_tokens = sum(token_usages)

    passed = (
        precision_at_5 >= 0.85
        and recall_at_10 >= 0.80
        and sensitive_leaks == 0
        and cross_domain_leaks == 0
        and cross_domain_denied
        and conflict_detected
        and confirmed_outranks_disputed
        and token_budget_respected
        and provenance_ok
    )
    return EvalReport(
        golden_cases=n,
        precision_at_5=round(precision_at_5, 4),
        recall_at_10=round(recall_at_10, 4),
        mrr=round(mrr, 4),
        mean_latency_ms=round(mean_latency, 2),
        p95_latency_ms=round(sorted_lat[p95_idx], 2),
        total_context_tokens=total_tokens,
        mean_context_tokens=round(total_tokens / n, 2),
        sensitive_leaks=sensitive_leaks,
        cross_domain_leaks=cross_domain_leaks,
        cross_domain_denied=cross_domain_denied,
        conflict_detected=conflict_detected,
        confirmed_outranks_disputed=confirmed_outranks_disputed,
        token_budget_respected=token_budget_respected,
        provenance_preserved=provenance_ok,
        passed=passed,
    )


async def run_eval() -> int:
    settings = get_settings()
    async with session_scope() as db:
        user = await get_by_email(db, "owner@nexora.app")
        if user is None:
            user = await create_owner(
                db,
                email="owner@nexora.app",
                password="correct-horse-battery-staple-eval",
                display_name="Eval Owner",
            )
        report = await evaluate_session(db, user=user, settings=settings)

    await dispose_engine()

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")

    print(f"golden_cases={report.golden_cases}")
    print(f"precision@{K} = {report.precision_at_5:.3f} (threshold >= 0.85)")
    print(f"recall@{RECALL_K} = {report.recall_at_10:.3f} (threshold >= 0.80)")
    print(f"mrr = {report.mrr:.3f}")
    print(f"mean_retrieval_latency_ms = {report.mean_latency_ms:.2f}")
    print(f"p95_retrieval_latency_ms = {report.p95_latency_ms:.2f}")
    print(f"total_context_tokens = {report.total_context_tokens}")
    print(f"sensitive_leaks = {report.sensitive_leaks}")
    print(f"cross_domain_leaks = {report.cross_domain_leaks}")
    print(f"cross_domain_denied = {report.cross_domain_denied}")
    print(f"conflict_detected = {report.conflict_detected}")
    print(f"confirmed_outranks_disputed = {report.confirmed_outranks_disputed}")
    print(f"token_budget_respected = {report.token_budget_respected}")
    print(f"provenance_preserved = {report.provenance_preserved}")
    print("status = " + ("PASS" if report.passed else "FAIL"))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_eval()))
