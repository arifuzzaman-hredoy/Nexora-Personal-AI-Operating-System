# mypy: ignore-errors
"""Voice service (Phase 6 + Step 2): Bangla/English STT and TTS.

Browser Web Speech remains an instant fallback in the web client. Server-side
TTS is free-first: Microsoft Edge neural voices (``edge-tts``, no API key) are
primary, Groq PlayAI-TTS is the optional keyed fallback, and the deterministic
silent WAV remains a dev/test-only last resort. Nothing records continuously:
every capture is an explicit, single-purpose request from an authenticated
session, and voice turns enter the same orchestrator/permissions as typed chat.
"""

from __future__ import annotations

import asyncio
import importlib.util
import io
import re
import wave
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DependencyUnavailable, ValidationFailed
from app.modules.ai.models import AIProvider

MAX_AUDIO_BYTES = 10 * 1024 * 1024
SUPPORTED_LANGUAGES = ["en-US", "bn-BD", "auto"]
EDGE_TTS_VOICES: dict[str, dict[str, str]] = {
    "bn-BD": {
        "female": "bn-BD-NabanitaNeural",
        "male": "bn-BD-PradeepNeural",
    },
    "en-US": {
        "female": "en-US-AriaNeural",
        "male": "en-US-GuyNeural",
    },
}
_BANGLA_RE = re.compile(r"[\u0980-\u09FF]")
_EDGE_VOICE_RE = re.compile(r"^(bn|en)-[A-Z]{2}-[A-Za-z]+Neural$")
_WHISPER_LANGUAGES = {
    "auto": None,
    "bn": "bn",
    "bn-bd": "bn",
    "en": "en",
    "en-us": "en",
}

# Contextual decoder hint: primes Whisper toward Bangla script + Roman
# Banglish (Banglish) + English code-mixing, which otherwise gets garbled or
# forced into the wrong language on short phrases.
BILINGUAL_PROMPT = (
    "Bangla, Banglish, and English voice commands and conversation. "
    "বাংলা ও ইংরেজি কথোপকথন।"
)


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


def _edge_tts_available() -> bool:
    try:
        return importlib.util.find_spec("edge_tts") is not None
    except Exception:
        return False


def _normalize_language(language: str | None, text: str) -> str:
    raw = (language or "auto").strip().lower().replace("_", "-")
    if raw in {"", "auto"}:
        return "bn-BD" if _BANGLA_RE.search(text) else "en-US"
    if raw in {"bn", "bn-bd", "bangla", "bengali"}:
        return "bn-BD"
    if raw in {"en", "en-us", "english"}:
        return "en-US"
    raise ValidationFailed("language must be auto, bn-BD, or en-US")


def _normalize_gender(gender: str | None) -> str:
    raw = (gender or "female").strip().lower()
    if raw in {"female", "woman", "f"}:
        return "female"
    if raw in {"male", "man", "m"}:
        return "male"
    raise ValidationFailed("gender must be female or male")


def _resolve_tts_voice(
    *, text: str, language: str | None, gender: str | None, voice: str | None
) -> tuple[str, str, str]:
    """Return ``(language, edge_voice, groq_voice)``.

    An explicit ``*Neural`` voice wins and also fixes the language from its
    prefix. Non-Edge voice names are treated as Groq PlayAI voices; Edge still
    uses the natural default for the detected language.
    """
    lang = _normalize_language(language, text)
    normalized_gender = _normalize_gender(gender)
    edge_voice = EDGE_TTS_VOICES[lang][normalized_gender]
    groq_voice = "Fritz"
    requested = (voice or "auto").strip()
    lowered = requested.lower()
    if requested and lowered not in {"auto", "default", "fritz", "female", "male"}:
        if _EDGE_VOICE_RE.match(requested):
            edge_voice = requested
            if requested.startswith("bn-"):
                lang = "bn-BD"
            elif requested.startswith("en-"):
                lang = "en-US"
        else:
            groq_voice = requested
    return lang, edge_voice, groq_voice


def _whisper_language(language: str | None) -> str | None:
    """Map UI language codes to Whisper codes; ``auto`` passes ``None``."""
    raw = (language or "auto").strip().lower().replace("_", "-")
    if raw not in _WHISPER_LANGUAGES:
        raise ValidationFailed("language must be auto, bn-BD, or en-US")
    return _WHISPER_LANGUAGES[raw]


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


def _fake_synthesis(language: str, voice: str) -> dict[str, Any]:
    return {
        "audio": _silent_wav(),
        "content_type": "audio/wav",
        "provider": "fake",
        "language": language,
        "voice": voice,
        "live_verified": False,
        "note": (
            "Fake TTS (dev/test only): silent WAV placeholder, no speech "
            f"synthesized (language={language}, voice={voice})."
        ),
    }


def _clean_transcript(text: str) -> str:
    """Strip replacement chars (``\ufffd``) and trim a Whisper transcript."""
    return (text or "").replace("\ufffd", " ").strip()


def _trim_silence_wav(audio: bytes) -> bytes:
    """Trim leading/trailing near-silence from a WAV clip (16-bit PCM).

    Short voice commands often carry long silent heads/tails that make
    Whisper hallucinate or mis-detect language. Non-WAV input (browser WebM)
    and any parse failure pass through unchanged.
    """
    try:
        with wave.open(io.BytesIO(audio), "rb") as handle:
            params = handle.getparams()
            frames = handle.readframes(handle.getnframes())
    except (wave.Error, EOFError):
        return audio
    if params.sampwidth != 2 or not frames:
        return audio
    import array

    samples = array.array("h")
    usable = len(frames) - (len(frames) % 2 * params.nchannels)
    try:
        samples.frombytes(frames[:usable])
    except (ValueError, OverflowError):
        return audio
    channels = max(1, params.nchannels)
    chunk_frames = max(1, params.framerate // 20)  # 50ms chunks
    chunk_samples = chunk_frames * channels
    energies: list[float] = []
    for start in range(0, len(samples) - chunk_samples + 1, chunk_samples):
        window = samples[start : start + chunk_samples]
        energies.append(sum(s * s for s in window) / max(1, len(window)))
    if not energies:
        return audio
    peak = max(energies)
    if peak <= 0:
        return audio
    threshold = max(40_000.0, peak * 0.02)
    first = next((i for i, e in enumerate(energies) if e >= threshold), None)
    if first is None:
        return audio
    last = next(i for i in range(len(energies) - 1, -1, -1) if energies[i] >= threshold)
    pad = 2  # keep 100ms of context on each side
    start_frame = max(0, first - pad) * chunk_frames
    end_frame = min(params.nframes, (last + pad + 1) * chunk_frames)
    if end_frame - start_frame >= params.nframes:
        return audio
    frame_bytes = params.nchannels * params.sampwidth
    trimmed = frames[start_frame * frame_bytes : end_frame * frame_bytes]
    out = io.BytesIO()
    with wave.open(out, "wb") as handle:
        handle.setparams(params)
        handle.writeframes(trimmed)
    return out.getvalue()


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
    audio = _trim_silence_wav(audio)

    # ``auto`` intentionally becomes None so Whisper can detect Bangla, English,
    # or code-mixed Banglish on its own.
    stt_language = _whisper_language(language)

    # Fake mode is a hard guarantee: never touch the network or load a model.
    if settings.voice_provider_mode == "fake":
        return _fake_transcription(stt_language)

    if _local_whisper_available():
        # Local CPU whisper: load the small model lazily, one model at a time.
        from faster_whisper import WhisperModel

        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, info = model.transcribe(
            io.BytesIO(audio), language=stt_language, prompt=BILINGUAL_PROMPT
        )
        text = _clean_transcript("".join(seg.text for seg in segments))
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

        # Bangla gets the full whisper-large-v3 when available (better
        # accuracy on short Bangla/Banglish phrases), turbo as fallback.
        preferred = "whisper-large-v3" if stt_language == "bn" else "whisper-large-v3-turbo"
        model_candidates = [preferred]
        if preferred != "whisper-large-v3-turbo":
            model_candidates.append("whisper-large-v3-turbo")
        payload: dict[str, Any] | None = None
        last_status = 0
        async with httpx.AsyncClient(timeout=30) as client:
            files = {"file": (filename, audio)}
            for model_name in model_candidates:
                data: dict[str, str] = {"model": model_name, "prompt": BILINGUAL_PROMPT}
                if stt_language:
                    data["language"] = stt_language
                resp = await client.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={"authorization": f"Bearer {key}"},
                    files=files,
                    data=data,
                )
                last_status = resp.status_code
                if resp.status_code < 400:
                    payload = resp.json()
                    break
        if payload is None:
            raise DependencyUnavailable(
                f"Hosted transcription failed (HTTP {last_status}); NOT VERIFIED"
            )
        return {
            "text": _clean_transcript(str(payload.get("text") or "")),
            "provider": "groq-whisper",
            "language": payload.get("language"),
            "live_verified": True,
            "note": "Groq Whisper via configured key (auto language detection when requested).",
        }

    if voice_fake_allowed(settings):
        return _fake_transcription(stt_language)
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


async def _edge_tts_synthesize(text: str, voice: str) -> bytes:
    import edge_tts

    audio = bytearray()
    # Tight, length-scaled budget: short replies should fail over to the Groq
    # fallback in seconds, not hang for a minute on one stalled provider.
    budget = min(30.0, max(12.0, 8.0 + len(text) / 150.0))
    async with asyncio.timeout(budget):
        communicate = edge_tts.Communicate(text, voice, receive_timeout=20)
        async for chunk in communicate.stream():
            if chunk.get("type") != "audio":
                continue
            data = chunk.get("data")
            if isinstance(data, (bytes, bytearray)):
                audio.extend(data)
    if not audio:
        raise DependencyUnavailable("Edge TTS returned no audio")
    return bytes(audio)


async def _groq_tts(*, key: str, text: str, voice: str) -> bytes:
    import httpx

    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            "https://api.groq.com/openai/v1/audio/speech",
            headers={"authorization": f"Bearer {key}", "content-type": "application/json"},
            json={"model": "playai-tts", "voice": voice, "input": text[:4000]},
        )
        if resp.status_code >= 400:
            raise DependencyUnavailable(
                f"Hosted TTS failed (HTTP {resp.status_code}); NOT VERIFIED"
            )
        if not resp.content:
            raise DependencyUnavailable("Hosted TTS returned no audio")
        return resp.content


async def synthesize(
    db: AsyncSession,
    *,
    settings: Any,
    text: str,
    voice: str = "auto",
    language: str | None = None,
    gender: str = "female",
) -> dict[str, Any]:
    if not text.strip():
        raise ValidationFailed("text is empty")
    if len(text) > 4_000:
        raise ValidationFailed("text exceeds 4000 characters")

    lang, edge_voice, groq_voice = _resolve_tts_voice(
        text=text, language=language, gender=gender, voice=voice
    )

    # Fake mode is a hard guarantee: never touch the network.
    if settings.voice_provider_mode == "fake":
        return _fake_synthesis(lang, edge_voice)

    errors: list[str] = []

    if _edge_tts_available():
        try:
            audio = await _edge_tts_synthesize(text[:4000], edge_voice)
            return {
                "audio": audio,
                "content_type": "audio/mpeg",
                "provider": "edge-tts",
                "language": lang,
                "voice": edge_voice,
                "live_verified": True,
                "note": (
                    "Microsoft Edge neural TTS (free, no API key) via edge-tts. "
                    "Audio is generated per explicit request and never stored."
                ),
            }
        except Exception as exc:
            errors.append(f"edge-tts: {type(exc).__name__}")

    key = await _groq_key(db, settings)
    if key:
        try:
            audio = await _groq_tts(key=key, text=text[:4000], voice=groq_voice)
            return {
                "audio": audio,
                "content_type": "audio/mpeg",
                "provider": "groq-tts",
                "language": lang,
                "voice": groq_voice,
                "live_verified": True,
                "note": "Groq PlayAI TTS via configured key (fallback).",
            }
        except Exception as exc:
            errors.append(f"groq-tts: {type(exc).__name__}")

    if voice_fake_allowed(settings):
        fake = _fake_synthesis(lang, edge_voice)
        if errors:
            fake["note"] = f"{fake['note']} Provider failures: {', '.join(errors)}."
        return fake

    detail = "; ".join(errors) if errors else "no provider available"
    raise DependencyUnavailable(
        f"No text-to-speech provider succeeded ({detail}); NOT VERIFIED. "
        "Install edge-tts, add a free-tier Groq key, or use browser speech."
    )


async def voice_status(db: AsyncSession, *, settings: Any) -> dict[str, Any]:
    key = await _groq_key(db, settings)
    whisper = _local_whisper_available()
    edge = _edge_tts_available()
    return {
        "browser_web_speech": True,
        "browser_wake_word": "explicit opt-in (toggle in chat; no background listening)",
        "local_whisper_installed": whisper,
        "edge_tts_available": edge,
        "groq_configured": bool(key),
        "fake_allowed": voice_fake_allowed(settings),
        "mode": settings.voice_provider_mode,
        "supported_languages": SUPPORTED_LANGUAGES,
        "tts_provider_chain": ["edge-tts", "groq-tts", "fake"],
        "default_voices": EDGE_TTS_VOICES,
        # A provider being available is not the same as having been exercised
        # with real audio in this environment.
        "live_verified": False,
        "note": (
            "Server voice uses free Edge neural TTS (Bangla bn-BD / English en-US), "
            "then optional Groq PlayAI TTS, then a fake dev/test placeholder. Browser "
            "Web Speech is an instant fallback. Every turn is explicit and enters the "
            "same orchestrator permissions/approvals as typed chat; nothing records in "
            "the background. live_verified becomes true only after a real audio test "
            "in this environment."
        ),
    }
