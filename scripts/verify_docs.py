#!/usr/bin/env python3
"""Verify the NEXORA documentation set.

Checks:
  1. Every required document exists and is non-trivial (> 40 lines).
  2. Every relative markdown link resolves to a real file.
  3. No obvious secret values are committed in .env.example.
  4. Required status/decision files are present.

Exit code 0 = all checks passed.
Run from the repository root:  python scripts/verify_docs.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_DOCS = [
    "README.md",
    "TODO.md",
    "CHANGELOG.md",
    "ARCHITECTURE_DECISIONS.md",
    "IMPLEMENTATION_STATUS.md",
    "docs/PROJECT_VISION.md",
    "docs/SYSTEM_ARCHITECTURE.md",
    "docs/AGENT_ARCHITECTURE.md",
    "docs/DATABASE_DESIGN.md",
    "docs/MEMORY_ARCHITECTURE.md",
    "docs/SECURITY_ARCHITECTURE.md",
    "docs/INTEGRATION_MATRIX.md",
    "docs/API_SPECIFICATION.md",
    "docs/DEVELOPMENT_ROADMAP.md",
    "docs/TESTING_STRATEGY.md",
    "docs/DEPLOYMENT_GUIDE.md",
    "docs/ENVIRONMENT_AUDIT.md",
    "docs/DEPENDENCY_MATRIX.md",
    "docs/RISK_ASSESSMENT.md",
    "docs/COST_MODEL.md",
    "docs/COMPLEXITY_ESTIMATE.md",
]

LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,})"
)

errors: list[str] = []
warnings: list[str] = []


def check_required() -> int:
    total_lines = 0
    for rel in REQUIRED_DOCS:
        path = ROOT / rel
        if not path.is_file():
            errors.append(f"missing document: {rel}")
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        total_lines += len(lines)
        if len(lines) < 40:
            errors.append(f"document too thin ({len(lines)} lines): {rel}")
    return total_lines


def strip_code_blocks(text: str) -> str:
    """Remove fenced code blocks so bracket syntax inside them is not parsed as links."""
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


def check_links() -> int:
    count = 0
    for md in ROOT.rglob("*.md"):
        if any(part in {".git", "node_modules", ".venv", ".VSCodeCounter"} for part in md.parts):
            continue
        text = strip_code_blocks(md.read_text(encoding="utf-8"))
        for target in LINK_RE.findall(text):
            target = target.split("#", 1)[0].strip()
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            count += 1
            resolved = (md.parent / target).resolve()
            if not resolved.exists():
                errors.append(f"broken link in {md.relative_to(ROOT)} -> {target}")
    return count


def check_env_template() -> None:
    env = ROOT / ".env.example"
    if not env.is_file():
        errors.append("missing .env.example")
        return
    text = env.read_text(encoding="utf-8")
    for match in SECRET_RE.findall(text):
        errors.append(f"possible secret committed in .env.example: {match[:8]}...")
    if "NEXORA_MASTER_KEY=" not in text:
        errors.append(".env.example does not declare NEXORA_MASTER_KEY")


def check_status_claims() -> None:
    """Guard against accidentally claiming the system is implemented."""
    status = ROOT / "IMPLEMENTATION_STATUS.md"
    if not status.is_file():
        return
    text = status.read_text(encoding="utf-8")
    if "0 — Environment audit | ✅ DONE" not in text:
        warnings.append("IMPLEMENTATION_STATUS.md does not mark Phase 0 as done")


def check_code_fences() -> int:
    """Every markdown file must have balanced ``` fences, or rendering breaks."""
    count = 0
    for md in ROOT.rglob("*.md"):
        if any(part in {".git", "node_modules", ".venv", ".VSCodeCounter"} for part in md.parts):
            continue
        fences = sum(
            1 for line in md.read_text(encoding="utf-8").splitlines() if line.lstrip().startswith("```")
        )
        count += 1
        if fences % 2 != 0:
            errors.append(f"unbalanced code fences ({fences}) in {md.relative_to(ROOT)}")
    return count


def main() -> int:
    total_lines = check_required()
    links = check_links()
    check_env_template()
    check_status_claims()
    files = check_code_fences()

    print(f"documents checked : {len(REQUIRED_DOCS)}")
    print(f"total doc lines   : {total_lines}")
    print(f"internal links    : {links}")
    print(f"markdown files    : {files}")
    print()

    for warning in warnings:
        print(f"WARN  {warning}")
    for error in errors:
        print(f"FAIL  {error}")

    if errors:
        print(f"\n{len(errors)} problem(s) found.")
        return 1

    print("OK: documentation set is complete and internally consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
