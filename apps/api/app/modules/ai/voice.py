# mypy: ignore-errors
"""Voice service (Phase 6): STT/TTS provider chain behind one permission path.

Browser Web Speech is the primary in-app path (see web chat voice UI); these
server endpoints serve clients without it and programmatic voice turns.
Chain: local whisper library (if installed) → hosted free-tier audio endpoint
when a key is configured (Groq Whisper / TTS) → deterministic fake (dev/tests
only, clearly labelled). Nothing records continuously: every call is an
explicit, single-purpose request from an authenticated session, and voice
turns enter the same orchestrator/permissions as typed chat.
"""

from __future__ import annotations

import io
import wave
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DependencyUnavailable, ValidationFailed
from app.modules.ai.models import AIProvider

MAX_AUDIO_BYTES = 10 * 1024 * 1024


def voice_fake_allowed(settings: Any) -> bool:
    if settings.voice_provider_mode == "fake":
        return True
    if settings.voice_provider_mode == "live":
        return False
    return not settings.is_production


async def _groq_key(db: AsyncSession, settings: Any) -> str | None:
    """Decrypt a configured Groq key (DB-first, environment fallback)."""
    row = await db.get(AIProvider, "groq")
    if row is not None and row.api_key_enc:
        from app.ai.providers.registry import _key_box

        try:
            return _key_box(settings).decrypt_text(row.api_key_enc, associated_data=b"groq")
        except Exception:
            return None
    return settings.provider_env_key("groq")


def _local_whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401

        return True
    except Exception:
        return False


def _fake_transcription(language: str | None) -> dict[str, Any]:
    return {
        "text": "",
        "provider": "fake",
        "language": language,
        "live_verified": False,
        "note": (
            "Fake voice provider (dev/test only): no transcription performed. "
            "Install faster-whisper locally or configure a Groq key in "
            "Settings → AI Models, or use browser voice in chat."
        ),
    }


def _fake_synthesis() -> dict[str, Any]:
    return {
        "audio": _silent_wav(),
        "content_type": "audio/wav",
        "provider": "fake",
        "live_verified": False,
        "note": "Fake TTS (dev/test only): silent WAV placeholder, no speech synthesized.",
    }


async def transcribe(
    db: AsyncSession,
    *,
    settings: Any,
    audio: bytes,
    filename: str = "audio.webm",
    language: str | None = None,
) -> dict[str, Any]:
    if not audio:
        raise ValidationFailed("audio is empty")
    if len(audio) > MAX_AUDIO_BYTES:
        raise ValidationFailed("audio exceeds 10 MB limit")

    # Fake mode is a hard guarantee: never touch the network or load a model.
    if settings.voice_provider_mode == "fake":
        return _fake_transcription(language)

    if _local_whisper_available():
        # Local CPU whisper: load the small model lazily, one model at a time.
        from faster_whisper import WhisperModel

        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, info = model.transcribe(io.BytesIO(audio), language=language)
        text = "".join(seg.text for seg in segments).strip()
        return {
            "text": text,
            "provider": "local-whisper",
            "language": getattr(info, "language", None),
            "live_verified": True,
            "note": "Local faster-whisper (tiny/int8, CPU).",
        }

    key = await _groq_key(db, settings)
    if key:
        import httpx

        async with httpx.AsyncClient(timeout=60) as client:
            files = {"file": (filename, audio)}
            data: dict[str, str] = {"model": "whisper-large-v3-turbo"}
            if language:
                data["language"] = language
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"authorization": f"Bearer {key}"},
                files=files,
                data=data,
            )
            if resp.status_code >= 400:
                raise DependencyUnavailable(
                    f"Hosted transcription failed (HTTP {resp.status_code}); NOT VERIFIED"
                )
            payload = resp.json()
        return {
            "text": str(payload.get("text") or ""),
            "provider": "groq-whisper",
            "language": payload.get("language"),
            "live_verified": True,
            "note": "Groq Whisper via configured key.",
        }

    if voice_fake_allowed(settings):
        return _fake_transcription(language)
    raise DependencyUnavailable(
        "No speech-to-text provider configured (install local whisper, add a "
        "free-tier Groq key, or use browser voice)"
    )


def _silent_wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16_000)
        handle.writeframes(b"\x00\x00" * 3_200)  # 0.2 s of silence
    return buffer.getvalue()


async def synthesize(
    db: AsyncSession,
    *,
    settings: Any,
    text: str,
    voice: str = "Fritz",
) -> dict[str, Any]:
    if not text.strip():
        raise ValidationFailed("text is empty")
    if len(text) > 4_000:
        raise ValidationFailed("text exceeds 4000 characters")
    # Fake mode is a hard guarantee: never touch the network.
    if settings.voice_provider_mode == "fake":
        return _fake_synthesis()
    key = await _groq_key(db, settings)
    if key:
        import httpx

        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/speech",
                headers={"authorization": f"Bearer {key}", "content-type": "application/json"},
                json={"model": "playai-tts", "voice": voice, "input": text[:4000]},
            )
            if resp.status_code >= 400:
                raise DependencyUnavailable(
                    f"Hosted TTS failed (HTTP {resp.status_code}); NOT VERIFIED"
                )
            return {
                "audio": resp.content,
                "content_type": "audio/mpeg",
                "provider": "groq-tts",
                "live_verified": True,
                "note": "Groq TTS via configured key.",
            }
    if voice_fake_allowed(settings):
        return _fake_synthesis()
    raise DependencyUnavailable(
        "No text-to-speech provider configured (add a free-tier key or use browser speech)"
    )


async def voice_status(db: AsyncSession, *, settings: Any) -> dict[str, Any]:
    key = await _groq_key(db, settings)
    whisper = _local_whisper_available()
    return {
        "browser_web_speech": True,
        "browser_wake_word": "explicit opt-in (toggle in chat; no background listening)",
        "local_whisper_installed": whisper,
        "groq_configured": bool(key),
        "fake_allowed": voice_fake_allowed(settings),
        "mode": settings.voice_provider_mode,
        # A provider being available is not the same as having been exercised
        # with real audio in this environment.
        "live_verified": False,
        "note": (
            "Browser voice runs in your browser with explicit mic consent and enters "
            "the same orchestrator permissions/approvals as typed chat. Chrome's Web "
            "Speech may use the browser vendor's cloud service; wake word is explicit "
            "opt-in. Server STT/TTS is marked live_verified only after a real audio "
            "test in this environment."
        ),
    }
