# mypy: ignore-errors
"""Career AI-assisted analysis (evidence-based; nothing submitted or invented).

Resume analysis, job-requirement matching, skill-gap analysis, interview
preparation, application tracking, career progress. Findings reference recorded
data only; honest gaps are stated; nothing submits applications or sends
messages; no resume content, results, or qualifications are invented.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.deps import CsrfProtected, CurrentUser, DbSession
from app.core.errors import NotFound
from app.modules.life.base import audit_life
from app.modules.life.factory import serialize
from app.modules.life.models import (
    CareerProfile,
    Certification,
    Interview,
    JobApplication,
    JobDescription,
    PortfolioItem,
    ResumeVersion,
    Skill,
    SkillRequirement,
)

router = APIRouter(prefix="/career", tags=["career"])

# ---------------------------------------------------------------------------
# Career profile (one per owner)
# ---------------------------------------------------------------------------


class CareerProfileFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: str | None = Field(None, max_length=300)
    summary: str | None = Field(None, max_length=4000)
    current_role: str | None = Field(None, max_length=200)
    current_company: str | None = Field(None, max_length=200)
    industry: str | None = Field(None, max_length=120)
    location: str | None = Field(None, max_length=200)
    years_experience: float | None = Field(None, ge=0)
    website: str | None = Field(None, max_length=500)
    linkedin_url: str | None = Field(None, max_length=500)
    github_url: str | None = Field(None, max_length=500)
    career_goals: list[str] | None = None
    status: str | None = Field(None, max_length=32)
    metadata: dict[str, Any] | None = None


@router.get("/profile")
async def get_career_profile(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    from app.modules.life.factory import serialize

    row = await db.scalar(select(CareerProfile).where(CareerProfile.user_id == user.id))
    if row is None:
        row = CareerProfile(user_id=user.id)
        db.add(row)
        await db.flush()
        await db.commit()
    return serialize(row)


@router.patch("/profile")
async def update_career_profile(
    payload: CareerProfileFields, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    from app.modules.life.factory import serialize

    row = await db.scalar(select(CareerProfile).where(CareerProfile.user_id == user.id))
    if row is None:
        row = CareerProfile(user_id=user.id)
        db.add(row)
        await db.flush()
    data = payload.model_dump(exclude_unset=True)
    for name, value in data.items():
        if name == "metadata":
            row.meta = value or {}
        elif value is not None:
            setattr(row, name, value)
    await db.flush()
    await audit_life(db, user.id, "career.profile.updated", "career_profile", str(row.id))
    await db.commit()
    return serialize(row)


_STOPWORDS = {
    "and",
    "or",
    "the",
    "a",
    "an",
    "to",
    "of",
    "in",
    "for",
    "with",
    "on",
    "at",
    "is",
    "are",
    "be",
    "as",
    "by",
    "we",
    "you",
    "will",
    "our",
    "your",
    "must",
    "have",
    "has",
    "experience",
    "years",
    "year",
    "work",
    "working",
    "strong",
    "knowledge",
    "skills",
    "skill",
    "ability",
    "team",
    "role",
    "job",
    "plus",
}


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.\-]{1,40}", (text or "").lower())
    return [word for word in words if word not in _STOPWORDS]


async def _recorded_skills(db: DbSession, user_id: uuid.UUID) -> list[Skill]:
    return list(
        (
            await db.scalars(
                select(Skill).where(Skill.user_id == user_id, Skill.status != "deleted")
            )
        ).all()
    )


# ---------------------------------------------------------------------------
# Resume analysis
# ---------------------------------------------------------------------------


@router.post("/resumes/{resume_id}/analyze")
async def analyze_resume(
    resume_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    resume = await db.scalar(
        select(ResumeVersion).where(ResumeVersion.id == resume_id, ResumeVersion.user_id == user.id)
    )
    if resume is None:
        raise NotFound("resume version not found")
    content = resume.content or ""
    tokens = _tokens(content)
    skills = await _recorded_skills(db, user.id)
    recorded_skill_names = {skill.name.lower(): skill for skill in skills}
    mentioned_skills = sorted({name for name in recorded_skill_names if name in content.lower()})
    certifications = list(
        (
            await db.scalars(
                select(Certification).where(
                    Certification.user_id == user.id, Certification.status != "deleted"
                )
            )
        ).all()
    )
    mentioned_certs = sorted(
        {cert.name for cert in certifications if cert.name.lower() in content.lower()}
    )

    sections_present = {
        "summary": bool(re.search(r"(?i)\b(summary|profile|objective)\b", content)),
        "experience": bool(re.search(r"(?i)\b(experience|employment|work history)\b", content)),
        "education": bool(re.search(r"(?i)\b(education|degree|university|college)\b", content)),
        "skills": bool(re.search(r"(?i)\bskills\b", content)) or bool(mentioned_skills),
        "projects": bool(re.search(r"(?i)\bprojects?\b", content)),
        "certifications": bool(mentioned_certs)
        or bool(re.search(r"(?i)\bcertifications?\b", content)),
    }
    length_words = len(tokens)
    findings = []
    if length_words < 150:
        findings.append("Resume is short; expand recorded experience and achievements.")
    if length_words > 1200:
        findings.append("Resume is long; consider trimming to recorded highlights.")
    for name, present in sections_present.items():
        if not present:
            findings.append(f"No recorded '{name}' section detected in this version.")
    return {
        "resume_id": str(resume.id),
        "version": resume.version,
        "word_count": length_words,
        "sections_present": sections_present,
        "recorded_skills_mentioned": mentioned_skills,
        "recorded_skills_not_mentioned": sorted(
            set(recorded_skill_names) - {n.lower() for n in mentioned_skills}
        ),
        "recorded_certifications_mentioned": mentioned_certs,
        "findings": findings,
        "note": (
            "Analysis checks structure + overlap with recorded skills/certifications only. "
            "No qualifications, achievements, or results are invented."
        ),
    }


# ---------------------------------------------------------------------------
# Job requirement matching + skill-gap analysis
# ---------------------------------------------------------------------------


async def _match(job_description_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    jd = await db.scalar(
        select(JobDescription).where(
            JobDescription.id == job_description_id, JobDescription.user_id == user.id
        )
    )
    if jd is None:
        raise NotFound("job description not found")

    requirements_rows = list(
        (
            await db.scalars(
                select(SkillRequirement).where(SkillRequirement.job_description_id == jd.id)
            )
        ).all()
    )
    requirements_source = (
        "recorded_skill_requirements" if requirements_rows else "extracted_keywords"
    )
    if requirements_rows:
        required_names = [row.skill_name for row in requirements_rows if row.is_required]
        optional_names = [row.skill_name for row in requirements_rows if not row.is_required]
    else:
        # Fall back to extracting candidate keywords from recorded content; these
        # are *extracted* requirements, not invented ones.
        tokens = _tokens(jd.content or "")
        freq: dict[str, int] = {}
        for token in tokens:
            freq[token] = freq.get(token, 0) + 1
        ranked = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)
        required_names = [word for word, _count in ranked[:15] if len(word) > 2]
        optional_names = []

    skills = await _recorded_skills(db, user.id)
    certifications = list(
        (
            await db.scalars(
                select(Certification).where(
                    Certification.user_id == user.id, Certification.status != "deleted"
                )
            )
        ).all()
    )
    known = {skill.name.lower(): skill for skill in skills}
    known_certs = {cert.name.lower() for cert in certifications}
    resumes = list(
        (await db.scalars(select(ResumeVersion).where(ResumeVersion.user_id == user.id))).all()
    )
    resume_text = "\n".join(resume.content or "" for resume in resumes).lower()
    haystack_extra = " ".join(known_certs)

    def _match_level(name: str) -> str:
        key = name.lower().strip()
        if key in known:
            skill = known[key]
            return "recorded_skill" if skill.proficiency >= 3 else "recorded_skill_low_proficiency"
        if key in known_certs:
            return "recorded_certification"
        if re.search(rf"(?i)\b{re.escape(key)}\b", resume_text):
            return "mentioned_in_recorded_resume"
        if key in haystack_extra:
            return "recorded_certification"
        return "gap"

    required_analysis = [
        {"requirement": name, "match": _match_level(name), "required": True}
        for name in required_names
    ]
    optional_analysis = [
        {"requirement": name, "match": _match_level(name), "required": False}
        for name in optional_names
    ]
    matched = [item for item in required_analysis if item["match"] != "gap"]
    gaps = [item for item in required_analysis if item["match"] == "gap"]
    weak = [item for item in required_analysis if item["match"] == "recorded_skill_low_proficiency"]
    match_rate = round(len(matched) / len(required_analysis), 3) if required_analysis else None
    return {
        "job_description_id": str(jd.id),
        "title": jd.title,
        "requirements_source": requirements_source,
        "requirements_total": len(required_analysis),
        "matched": matched,
        "match_rate_required": match_rate,
        "skill_gaps": gaps,
        "weak_proficiency": weak,
        "optional_requirements": optional_analysis,
        "suggested_next_steps": [
            {
                "gap": item["requirement"],
                "suggestion": f"Gain recorded evidence for {item['requirement']}",
            }
            for item in gaps[:10]
        ],
        "note": "Matching uses recorded skills, certifications, and resumes only; nothing is assumed or invented.",  # noqa: E501
    }


@router.post("/job-descriptions/{job_description_id}/match")
async def match_job(
    job_description_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    return await _match(job_description_id, db, user)


@router.post("/job-descriptions/{job_description_id}/gap-analysis")
async def gap_analysis(
    job_description_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    result = await _match(job_description_id, db, user)
    return {
        "job_description_id": result["job_description_id"],
        "skill_gaps": result["skill_gaps"],
        "weak_proficiency": result["weak_proficiency"],
        "suggested_next_steps": result["suggested_next_steps"],
        "note": result["note"],
    }


# ---------------------------------------------------------------------------
# Interview preparation
# ---------------------------------------------------------------------------


@router.post("/interviews/{interview_id}/prepare")
async def prepare_interview(
    interview_id: uuid.UUID, db: DbSession, user: CurrentUser, _csrf: CsrfProtected
) -> dict[str, Any]:
    interview = await db.scalar(
        select(Interview).where(Interview.id == interview_id, Interview.user_id == user.id)
    )
    if interview is None:
        raise NotFound("interview not found")
    application: JobApplication | None = None
    if interview.job_application_id:
        application = await db.scalar(
            select(JobApplication).where(
                JobApplication.id == interview.job_application_id, JobApplication.user_id == user.id
            )
        )
    match_info: dict[str, Any] | None = None
    if application is not None and application.job_description_id:
        match_info = await _match(application.job_description_id, db, user)

    recorded_notes = interview.notes or ""
    questions = [
        "Tell me about yourself.",
        "Why are you interested in this role?",
        "Describe a relevant project or achievement.",
        "What are your strongest relevant skills?",
        "What are your questions for us?",
    ]
    if interview.interview_type == "technical":
        questions.extend(
            [
                "Walk through a technical problem you solved recently.",
                "How do you verify correctness of your work?",
            ]
        )
    if match_info:
        for item in match_info["skill_gaps"][:5]:
            questions.append(f"Do you have experience with {item['requirement']}?")
    checklist = [
        "Review recorded resume version used for this application",
        "Review recorded company notes + job description",
        "Prepare concrete recorded examples",
        "Confirm logistics + meeting link (no messages are sent by NEXORA)",
    ]
    return {
        "interview": serialize(interview),
        "application": serialize(application) if application else None,
        "suggested_questions": questions,
        "checklist": checklist,
        "skill_match": match_info,
        "recorded_notes": recorded_notes,
        "note": "Preparation references recorded data only; no claims are added.",
    }


# ---------------------------------------------------------------------------
# Application tracking + progress
# ---------------------------------------------------------------------------


@router.get("/applications/summary")
async def application_tracking(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    rows = list(
        (
            await db.scalars(
                select(JobApplication).where(
                    JobApplication.user_id == user.id, JobApplication.status != "deleted"
                )
            )
        ).all()
    )
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[row.status or "active"] = by_status.get(row.status or "active", 0) + 1
    interviews = list(
        (
            await db.scalars(
                select(Interview).where(Interview.user_id == user.id, Interview.status != "deleted")
            )
        ).all()
    )
    return {
        "applications_total": len(rows),
        "by_status": by_status,
        "interviews_scheduled": sum(1 for i in interviews if i.status in {"scheduled", "active"}),
        "offers": by_status.get("offer", 0),
        "rejected": by_status.get("rejected", 0),
        "note": "No applications are submitted or messages sent without explicit user approval.",
    }


@router.get("/progress")
async def career_progress(db: DbSession, user: CurrentUser) -> dict[str, Any]:
    goals_total = int(
        await db.scalar(
            select(func.count())
            .select_from(JobApplication)
            .where(JobApplication.user_id == user.id)
        )
        or 0
    )
    portfolio = int(
        await db.scalar(
            select(func.count())
            .select_from(PortfolioItem)
            .where(PortfolioItem.user_id == user.id, PortfolioItem.status != "deleted")
        )
        or 0
    )
    apps = await application_tracking(db, user)
    return {
        "applications": apps,
        "portfolio_items": portfolio,
        "job_related_records": goals_total,
        "note": "Only recorded data is reported.",
    }
