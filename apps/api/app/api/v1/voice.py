# mypy: ignore-errors
"""Voice API (Phase 6): status, single-shot transcribe, synthesize.

Every endpoint requires an authenticated session + CSRF on mutations.
Audio is transcribed/synthesized per explicit request only — there is no
background or continuous recording anywhere in NEXORA.
"""

from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import AppSettings, CsrfProtected, CurrentUser, DbSession, audit_actor
from app.modules.ai import voice as voice_service
from app.modules.audit import service as audit

router = APIRouter(prefix="/voice", tags=["voice"])


@router.get("/status")
async def status(db: DbSession, user: CurrentUser, settings: AppSettings) -> dict:
    return await voice_service.voice_status(db, settings=settings)


@router.post("/transcribe")
async def transcribe(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    audio: UploadFile = File(...),
    language: str | None = Form(default=None),
) -> dict:
    data = await audio.read()
    result = await voice_service.transcribe(
        db,
        settings=settings,
        audio=data,
        filename=audio.filename or "audio.webm",
        language=language,
    )
    await audit.record(
        db, actor_type="user", actor_id=audit_actor(user), action="voice.transcribe",
        outcome="allowed", target_type="voice", target_id=result["provider"], level=1,
        meta={"bytes": len(data), "chars": len(result["text"])},
    )
    await db.commit()
    return {
        "text": result["text"],
        "provider": result["provider"],
        "language": result.get("language"),
        "live_verified": result["live_verified"],
        "note": result["note"],
    }


class SynthesizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)
    # ``auto`` picks a natural Edge neural voice from the text language;
    # explicit ``*Neural`` names override it. Non-Edge names are passed to the
    # optional Groq PlayAI fallback.
    voice: str = Field(default="auto", max_length=60)
    language: str | None = Field(default=None, max_length=20)
    gender: str = Field(default="female", max_length=10)


@router.post("/synthesize")
async def synthesize(
    payload: SynthesizeRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> Response:
    result = await voice_service.synthesize(
        db,
        settings=settings,
        text=payload.text,
        voice=payload.voice,
        language=payload.language,
        gender=payload.gender,
    )
    await audit.record(
        db, actor_type="user", actor_id=audit_actor(user), action="voice.synthesize",
        outcome="allowed", target_type="voice", target_id=result["provider"], level=1,
        meta={
            "chars": len(payload.text),
            "language": result.get("language"),
            "voice": result.get("voice"),
        },
    )
    await db.commit()
    return Response(
        content=result["audio"],
        media_type=result["content_type"],
        headers={
            "X-Voice-Provider": result["provider"],
            "X-Voice-Language": str(result.get("language") or ""),
            "X-Voice-Name": str(result.get("voice") or ""),
        },
    )
