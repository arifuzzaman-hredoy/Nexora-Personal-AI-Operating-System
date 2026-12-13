"""Step 2 voice tests: free Bangla/English neural TTS + honest fake mode.

These tests never touch the network. Edge TTS, Groq and the database are
stubbed; the fake provider guarantees are asserted explicitly.
"""

from __future__ import annotations

import io
import wave
from collections.abc import AsyncIterator

import pytest
from app.core.errors import DependencyUnavailable, ValidationFailed
from app.modules.ai import voice


class _FakeDb:
    async def get(self, model: object, key: object) -> None:
        return None


class _Settings:
    def __init__(
        self,
        mode: str = "fake",
        *,
        production: bool = False,
        groq_key: str | None = None,
    ) -> None:
        self.voice_provider_mode = mode
        self.is_production = production
        self._groq_key = groq_key

    def provider_env_key(self, provider: str) -> str | None:
        return self._groq_key if provider == "groq" else None


# ---------------------------------------------------------------------------
# Language and voice selection
# ---------------------------------------------------------------------------


def test_auto_language_detects_bangla_script_and_english() -> None:
    assert voice._normalize_language(None, "আমি ভালো আছি") == "bn-BD"
    assert voice._normalize_language("auto", "Hello there") == "en-US"
    assert voice._normalize_language("bn", "Hello") == "bn-BD"
    assert voice._normalize_language("en-US", "আমি") == "en-US"

    with pytest.raises(ValidationFailed):
        voice._normalize_language("fr-FR", "bonjour")


def test_natural_bangla_and_english_voice_defaults() -> None:
    lang, edge, groq = voice._resolve_tts_voice(
        text="আমি ভালো আছি", language="auto", gender="female", voice="auto"
    )
    assert (lang, edge, groq) == ("bn-BD", "bn-BD-NabanitaNeural", "Fritz")

    lang, edge, _ = voice._resolve_tts_voice(
        text="Hello", language=None, gender="male", voice="auto"
    )
    assert (lang, edge) == ("en-US", "en-US-GuyNeural")

    # An explicit Edge voice wins and fixes the language from its prefix.
    lang, edge, _ = voice._resolve_tts_voice(
        text="Hello", language="en-US", gender="female", voice="bn-BD-PradeepNeural"
    )
    assert (lang, edge) == ("bn-BD", "bn-BD-PradeepNeural")

    with pytest.raises(ValidationFailed):
        voice._resolve_tts_voice(
            text="Hello", language="en-US", gender="robot", voice="auto"
        )


def test_whisper_language_mapping() -> None:
    assert voice._whisper_language("auto") is None
    assert voice._whisper_language("bn-BD") == "bn"
    assert voice._whisper_language("en-US") == "en"
    assert voice._whisper_language("bn") == "bn"
    assert voice._whisper_language("en") == "en"

    with pytest.raises(ValidationFailed):
        voice._whisper_language("fr-FR")


# ---------------------------------------------------------------------------
# Fake mode guarantees
# ---------------------------------------------------------------------------


async def test_fake_synthesis_returns_deterministic_silent_wav() -> None:
    result = await voice.synthesize(
        _FakeDb(),
        settings=_Settings("fake"),
        text="আমি ভালো আছি",
        language="auto",
        gender="male",
    )
    assert result["provider"] == "fake"
    assert result["content_type"] == "audio/wav"
    assert result["language"] == "bn-BD"
    assert result["voice"] == "bn-BD-PradeepNeural"
    assert result["live_verified"] is False
    assert result["audio"][:4] == b"RIFF"
    with wave.open(io.BytesIO(result["audio"])) as handle:
        assert handle.getnframes() == 3_200  # 0.2 s at 16 kHz


async def test_fake_transcription_maps_language_and_never_uses_network() -> None:
    result = await voice.transcribe(
        _FakeDb(),
        settings=_Settings("fake"),
        audio=b"\x00" * 64,
        language="bn-BD",
    )
    assert result["provider"] == "fake"
    assert result["language"] == "bn"
    assert result["live_verified"] is False

    auto = await voice.transcribe(
        _FakeDb(),
        settings=_Settings("fake"),
        audio=b"\x00" * 64,
        language="auto",
    )
    assert auto["language"] is None


async def test_transcribe_rejects_empty_audio() -> None:
    with pytest.raises(ValidationFailed):
        await voice.transcribe(
            _FakeDb(), settings=_Settings("fake"), audio=b"", language="auto"
        )


# ---------------------------------------------------------------------------
# Edge TTS provider chain
# ---------------------------------------------------------------------------


async def test_edge_tts_helper_streams_only_audio_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    import edge_tts

    class _FakeCommunicate:
        def __init__(self, text: str, voice: str, **kwargs: object) -> None:
            self.text = text
            self.voice = voice
            self.kwargs = kwargs

        async def stream(self) -> AsyncIterator[dict[str, object]]:
            yield {"type": "audio", "data": b"ID3"}
            yield {"type": "WordBoundary", "data": b"ignored"}
            yield {"type": "audio", "data": b"\x00\x01"}

    monkeypatch.setattr(edge_tts, "Communicate", _FakeCommunicate)
    audio = await voice._edge_tts_synthesize("hello", "en-US-AriaNeural")
    assert audio == b"ID3\x00\x01"


async def test_synthesize_prefers_free_edge_tts_for_bangla(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, str] = {}

    async def fake_edge(text: str, voice_name: str) -> bytes:
        captured["text"] = text
        captured["voice"] = voice_name
        return b"ID3edge"

    monkeypatch.setattr(voice, "_edge_tts_available", lambda: True)
    monkeypatch.setattr(voice, "_edge_tts_synthesize", fake_edge)

    result = await voice.synthesize(
        _FakeDb(),
        settings=_Settings("auto", production=True),
        text="আমি ভালো আছি",
        language="auto",
        gender="female",
    )
    assert result["provider"] == "edge-tts"
    assert result["content_type"] == "audio/mpeg"
    assert result["language"] == "bn-BD"
    assert result["voice"] == "bn-BD-NabanitaNeural"
    assert captured["voice"] == "bn-BD-NabanitaNeural"


async def test_synthesize_falls_back_to_groq_playai(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing_edge(text: str, voice_name: str) -> bytes:
        raise RuntimeError("edge down")

    async def fake_key(db: object, settings: object) -> str:
        return "gsk-test"

    captured: dict[str, str] = {}

    async def fake_groq(*, key: str, text: str, voice: str) -> bytes:
        captured["key"] = key
        captured["voice"] = voice
        return b"ID3groq"

    monkeypatch.setattr(voice, "_edge_tts_available", lambda: True)
    monkeypatch.setattr(voice, "_edge_tts_synthesize", failing_edge)
    monkeypatch.setattr(voice, "_groq_key", fake_key)
    monkeypatch.setattr(voice, "_groq_tts", fake_groq)

    result = await voice.synthesize(
        _FakeDb(),
        settings=_Settings("auto", production=True),
        text="Hello",
        language="en-US",
        gender="female",
    )
    assert result["provider"] == "groq-tts"
    assert result["voice"] == "Fritz"
    assert captured == {"key": "gsk-test", "voice": "Fritz"}


async def test_synthesize_fake_fallback_is_dev_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing_edge(text: str, voice_name: str) -> bytes:
        raise RuntimeError("edge down")

    async def no_key(db: object, settings: object) -> None:
        return None

    monkeypatch.setattr(voice, "_edge_tts_available", lambda: True)
    monkeypatch.setattr(voice, "_edge_tts_synthesize", failing_edge)
    monkeypatch.setattr(voice, "_groq_key", no_key)

    dev = await voice.synthesize(
        _FakeDb(),
        settings=_Settings("auto", production=False),
        text="Hello",
        language="en-US",
    )
    assert dev["provider"] == "fake"
    assert "edge-tts: RuntimeError" in dev["note"]

    with pytest.raises(DependencyUnavailable):
        await voice.synthesize(
            _FakeDb(),
            settings=_Settings("auto", production=True),
            text="Hello",
            language="en-US",
        )


async def test_voice_status_reports_step2_capabilities() -> None:
    status = await voice.voice_status(_FakeDb(), settings=_Settings("fake"))
    assert status["edge_tts_available"] is True
    assert status["supported_languages"] == ["en-US", "bn-BD", "auto"]
    assert status["tts_provider_chain"] == ["edge-tts", "groq-tts", "fake"]
    assert status["default_voices"]["bn-BD"] == {
        "female": "bn-BD-NabanitaNeural",
        "male": "bn-BD-PradeepNeural",
    }
    assert status["default_voices"]["en-US"] == {
        "female": "en-US-AriaNeural",
        "male": "en-US-GuyNeural",
    }
    assert status["live_verified"] is False
