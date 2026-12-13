"""Step 2 voice API tests: schema, free-TTS status and fake-mode guarantees."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_voice_status_reports_free_neural_tts(
    client: AsyncClient, owner: dict
) -> None:
    response = await client.get("/api/v1/voice/status", headers=owner["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["edge_tts_available"] is True
    assert body["supported_languages"] == ["en-US", "bn-BD", "auto"]
    assert body["tts_provider_chain"] == ["edge-tts", "groq-tts", "fake"]
    assert body["default_voices"]["bn-BD"]["female"] == "bn-BD-NabanitaNeural"
    assert body["live_verified"] is False


@pytest.mark.asyncio
async def test_synthesize_accepts_bangla_language_and_gender(
    client: AsyncClient, owner: dict
) -> None:
    response = await client.post(
        "/api/v1/voice/synthesize",
        headers=owner["headers"],
        json={
            "text": "আমি ভালো আছি",
            "language": "bn-BD",
            "gender": "male",
            "voice": "auto",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["x-voice-provider"] == "fake"
    assert response.headers["x-voice-language"] == "bn-BD"
    assert response.headers["x-voice-name"] == "bn-BD-PradeepNeural"
    assert response.content[:4] == b"RIFF"


@pytest.mark.asyncio
async def test_synthesize_rejects_unknown_fields(
    client: AsyncClient, owner: dict
) -> None:
    response = await client.post(
        "/api/v1/voice/synthesize",
        headers=owner["headers"],
        json={"text": "hello", "unexpected": True},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_transcribe_maps_bn_bd_to_whisper_code(
    client: AsyncClient, owner: dict
) -> None:
    response = await client.post(
        "/api/v1/voice/transcribe",
        headers=owner["headers"],
        files={"audio": ("clip.webm", b"\x00" * 128, "audio/webm")},
        data={"language": "bn-BD"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "fake"
    assert body["language"] == "bn"
    assert body["live_verified"] is False


@pytest.mark.asyncio
async def test_transcribe_auto_language_leaves_detection_to_whisper(
    client: AsyncClient, owner: dict
) -> None:
    response = await client.post(
        "/api/v1/voice/transcribe",
        headers=owner["headers"],
        files={"audio": ("clip.webm", b"\x00" * 128, "audio/webm")},
        data={"language": "auto"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["language"] is None
