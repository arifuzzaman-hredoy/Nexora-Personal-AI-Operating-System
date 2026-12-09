#!/usr/bin/env python3
"""Owner personal-context import into NEXORA memory (Mission: knowledge integration).

Owner-controlled workflow:
    python scripts/import_owner_context.py --dry-run            # validate + preview
    python scripts/import_owner_context.py --apply --rollback-out <file.json>
    python scripts/import_owner_context.py --rollback <file.json>   # safe deletion

Rules enforced here:
* Owner-only: imports only for the single ``owner`` account.
* Source attribution: every record is ``source_type=import`` with
  ``source_ref=chatgpt_context_import`` (never presented as a direct owner
  statement; verification stays ``unverified`` for historical facts).
* Duplicate detection is the memory service's (near-duplicate → skipped and
  reported, never merged silently).
* No secrets: the dataset is plain personal context only.
* Rollback: ``--apply`` writes the created memory IDs so they can be deleted.

Run with DATABASE_PRIMARY=neon (set in the environment) to target production;
the connection string is never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "apps" / "api"))

SOURCE_REF = "chatgpt_context_import"

# Owner-supplied context from the mission prompt. Historical facts are
# imported as unverified records (import source) and must be owner-verified
# before any formal claim (CV, official status).
DEFAULT_DATASET: list[dict[str, str]] = [
    # ---- profile ----
    {"category": "personal", "kind": "fact", "content": "Owner full name: MD Arifuzzaman Hredoy."},
    {"category": "personal", "kind": "fact", "content": "Owner location: Rangpur City, Bangladesh."},
    {"category": "career", "kind": "fact", "content": "Owner professional direction: Junior DevOps Engineer, progressing toward AI DevOps Engineering."},
    {"category": "technical", "kind": "fact", "content": "Owner primary professional interests: DevOps, Linux, Docker, AWS, CI/CD, Terraform, Python, TypeScript, React, PostgreSQL, cloud infrastructure, automation, AI engineering, Infrastructure as Code."},
    {"category": "personal", "kind": "fact", "content": "Owner professional profiles (owner-provided references, do not modify): GitHub github.com/arifuzzaman-hredoy, LinkedIn linkedin.com/in/arifuzzaman-hredoy, portfolio oxytumzone.com."},
    # ---- education ----
    {"category": "academic", "kind": "fact", "content": "Owner education: Diploma in Computer Science and Technology at Rangpur Polytechnic Institute; admitted 2025, expected graduation 2029."},
    {"category": "academic", "kind": "fact", "content": "Owner semester results (historical records, not live status): Semester 1 GPA 3.93; Semester 2 GPA 3.69."},
    {"category": "goals", "kind": "goal", "content": "Owner academic goal: maintain or improve GPA, with a previously stated target of 4.00 in remaining semesters."},
    {"category": "academic", "kind": "fact", "content": "Owner diploma subjects include: Mathematics, Physics, Chemistry, English, Bangla, C Programming, Digital Electronics, IT Support and Services, Python Application Development."},
    # ---- learning preferences ----
    {"category": "preferences", "kind": "preference", "content": "Owner learning preferences: Bangla or Banglish explanations, English technical terminology, practical examples, commands with their execution environment identified, concept explanation before commands, why commands/configuration matter, verification steps and expected output, real projects over theory, exam-focused academic preparation."},
    {"category": "preferences", "kind": "preference", "content": "Owner does not necessarily understand every advanced English term; explain clearly without assuming fluency."},
    # ---- career/development history ----
    {"category": "career", "kind": "fact", "content": "Owner career history (learning and projects only, not employment claims): web development and DevOps learning; technologies used include TypeScript, Docker, React, PostgreSQL, MariaDB, Linux, AWS, CI/CD. Distinguish employment, internship, freelance, academic learning and personal projects; verify dates before presenting anything as current employment."},
    # ---- certifications / extracurricular (historical, owner must verify) ----
    {"category": "career", "kind": "fact", "content": "Owner certifications/extracurricular (historical records requiring owner verification before formal CV claims): NSDA Level 3 Web Design & Development for Freelancing; NSDA Level 3 Web Design; Byte Capsule Cybersecurity for Professionals; debate participation and certificates; Rover Scouts participation; Blood Donor Society participation."},
    # ---- projects ----
    {"category": "projects", "kind": "fact", "content": "Project NEXORA: Hybrid Personal AI Operating System for personal AI assistance, centralized memory, knowledge organization, project tracking, study management, tasks/reminders, AI planning, and web/desktop/mobile/Telegram/voice interfaces."},
    {"category": "projects", "kind": "fact", "content": "Project TaskFlow DevOps Platform: major DevOps portfolio project covering development, infrastructure, CI/CD, deployment, documentation, testing and future improvements."},
    {"category": "projects", "kind": "fact", "content": "Project Hredoy Portfolio Website (owner-supplied technology context): Next.js, React, Tailwind CSS, Go, PostgreSQL, Docker Compose, Nginx, AWS EC2, Cloudflare."},
    {"category": "projects", "kind": "fact", "content": "Project Terraform Infrastructure as Code: DevOps learning and portfolio direction; track modules, exercises and completed infrastructure projects."},
    {"category": "projects", "kind": "fact", "content": "Project Life Planning Platform: personal planning and management project; implementation status must be inspected, never assumed."},
]


def load_dataset(path: str | None) -> list[dict[str, str]]:
    if not path:
        return DEFAULT_DATASET
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise SystemExit("dataset must be a JSON array of records")
    required = {"category", "content"}
    for index, record in enumerate(raw):
        if not isinstance(record, dict) or not required <= set(record):
            raise SystemExit(f"record {index} must contain at least category and content")
        if any(key.lower() in {"password", "token", "secret", "api_key"} for key in record):
            raise SystemExit(f"record {index} looks like it contains a secret field; refusing")
    return raw


async def run(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    import app.models  # noqa: F401 - register all mappers (User relationships)
    from app.ai.embeddings import resolve_embedding_provider
    from app.core.config import get_settings
    from app.core.errors import Conflict
    from app.db.session import get_session_factory
    from app.modules.memory.service import MemoryService
    from app.modules.users.models import User

    settings = get_settings()
    factory = get_session_factory()
    async with factory() as db:
        owners = list((await db.scalars(select(User).where(User.role == "owner"))).all())
        if len(owners) != 1:
            raise SystemExit(f"expected exactly one owner account, found {len(owners)}")
        owner = owners[0]
        provider = await resolve_embedding_provider(db, settings)
        service = MemoryService(db, user=owner, settings=settings, provider=provider)

        if args.rollback:
            payload = json.loads(Path(args.rollback).read_text(encoding="utf-8"))
            ids = payload.get("created_ids", [])
            deleted = 0
            for memory_id in ids:
                try:
                    await service.delete(memory_id, force=True)
                    deleted += 1
                except Exception as exc:  # already deleted / not found
                    print(f"skip {memory_id}: {type(exc).__name__}")
            await db.commit()
            print(f"rollback deleted={deleted}/{len(ids)}")
            return 0

        dataset = load_dataset(args.dataset)
        created_ids: list[str] = []
        skipped: list[str] = []
        for index, record in enumerate(dataset):
            try:
                item = await service.create(
                    category=record["category"],
                    content=record["content"],
                    kind=record.get("kind", "fact"),
                    source_type="import",
                    source_id=f"owner-context-{index}",
                    source_ref=SOURCE_REF,
                    confidence=0.8,
                    sensitivity=record.get("sensitivity", "normal"),
                )
            except Conflict as exc:
                if exc.code != "DUPLICATE_MEMORY":
                    raise
                skipped.append(record["content"][:70])
                continue
            created_ids.append(str(item.id))
            print(f"[{index + 1}/{len(dataset)}] {record['category']:<12} {record['content'][:70]}")
        if args.apply:
            await db.commit()
        else:
            await db.rollback()
        print()
        print(f"mode={'apply' if args.apply else 'dry-run'} total={len(dataset)} created={len(created_ids)} duplicates_skipped={len(skipped)}")
        for dup in skipped:
            print(f"  duplicate: {dup}")
        if args.apply and args.rollback_out and created_ids:
            Path(args.rollback_out).write_text(
                json.dumps(
                    {"source_ref": SOURCE_REF, "created_ids": created_ids}, indent=2
                )
                + "\n",
                encoding="utf-8",
            )
            print(f"rollback file: {args.rollback_out}")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--rollback", metavar="ROLLBACK_FILE")
    parser.add_argument("--dataset", help="JSON array of {category, content, kind?, sensitivity?}")
    parser.add_argument("--rollback-out", help="write created IDs here on --apply")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
