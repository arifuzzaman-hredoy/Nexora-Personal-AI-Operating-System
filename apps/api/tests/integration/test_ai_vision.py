"""Step 4: vision analyze endpoint, SOUL preset, and daily briefing cards."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta

import pytest
from app.modules.ai.models import LLMCall
from app.modules.audit.models import AuditLog
from httpx import AsyncClient
from sqlalchemy import select

pytestmark = pytest.mark.integration

# 1x1 transparent PNG.
TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAA"
    "ASUVORK5CYII="
)
# Minimal JPEG-magic payload (sniffing only needs the SOI + APP0 markers).
TINY_JPEG_B64 = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 32 + b"\xff\xd9").decode()


async def _analyze(client: AsyncClient, owner: dict, **overrides: object):
    payload: dict[str, object] = {
        "image_base64": TINY_PNG_B64,
        "prompt": "What is in this image?",
        "source": "camera",
        "language": "en-US",
    }
    payload.update(overrides)
    return await client.post(
        "/api/v1/ai/vision/analyze", headers=owner["headers"], json=payload
    )


async def test_vision_requires_authentication(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/ai/vision/analyze", json={"image_base64": TINY_PNG_B64}
    )
    assert response.status_code == 401


async def test_vision_fake_mode_returns_deterministic_zero_cost_analysis(
    client: AsyncClient, owner: dict, db
) -> None:
    response = await _analyze(client, owner)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "fake"
    assert body["provider"] == "fake"
    assert body["cost_usd"] == 0.0
    assert body["media_type"] == "image/png"
    assert body["image_bytes"] > 0
    assert "fake vision" in body["analysis"]

    # Data-URL form is accepted too, and JPEG magic bytes are recognised.
    jpeg = await _analyze(
        client,
        owner,
        image_base64=f"data:image/jpeg;base64,{TINY_JPEG_B64}",
        source="screen",
        language="bn-BD",
    )
    assert jpeg.status_code == 200, jpeg.text
    assert jpeg.json()["media_type"] == "image/jpeg"
    assert jpeg.json()["source"] == "screen"

    # Usage is recorded at $0.00 and the audit chain carries the action.
    calls = list(
        (await db.scalars(select(LLMCall).where(LLMCall.provider == "fake"))).all()
    )
    assert calls
    assert all(call.cost_usd == 0 for call in calls)
    assert all(call.purpose == "classify" for call in calls)
    audit_rows = list(
        (
            await db.scalars(
                select(AuditLog).where(AuditLog.action == "ai.vision_analyze")
            )
        ).all()
    )
    assert len(audit_rows) == 2


async def test_vision_rejects_invalid_and_mismatched_images(
    client: AsyncClient, owner: dict
) -> None:
    not_base64 = await _analyze(client, owner, image_base64="!!!not-base64!!!")
    assert not_base64.status_code in (400, 422)

    not_image = await _analyze(
        client,
        owner,
        image_base64=base64.b64encode(b"hello, definitely not an image").decode(),
    )
    assert not_image.status_code == 400
    assert not_image.json()["error"]["code"] == "UNSUPPORTED_IMAGE_TYPE"

    mismatched = await _analyze(
        client,
        owner,
        image_base64=f"data:image/png;base64,{TINY_JPEG_B64}",
    )
    assert mismatched.status_code == 400
    assert mismatched.json()["error"]["code"] == "INVALID_IMAGE"


async def test_vision_rejects_oversized_and_extra_fields(
    client: AsyncClient, owner: dict
) -> None:
    oversized = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * (4 * 1024 * 1024)).decode()
    response = await _analyze(client, owner, image_base64=oversized)
    assert response.status_code in (400, 422)

    extra = await _analyze(client, owner, surprise_field="nope")
    assert extra.status_code in (400, 422)


async def test_soul_preset_defaults_then_persists(client: AsyncClient, owner: dict) -> None:
    default = await client.get("/api/v1/ai/soul", headers=owner["headers"])
    assert default.status_code == 200, default.text
    assert default.json()["is_custom"] is False
    assert default.json()["personality"] == "friendly"

    saved = await client.put(
        "/api/v1/ai/soul",
        headers=owner["headers"],
        json={"personality": "focused", "tone": "direct", "language": "bn-BD"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["is_custom"] is True
    assert saved.json()["language"] == "bn-BD"
    assert saved.json()["updated_at"] is not None

    reread = await client.get("/api/v1/ai/soul", headers=owner["headers"])
    assert reread.json()["personality"] == "focused"
    assert reread.json()["tone"] == "direct"
    assert reread.json()["language"] == "bn-BD"

    # Updating again replaces the same stored preset (no duplicate rows).
    again = await client.put(
        "/api/v1/ai/soul",
        headers=owner["headers"],
        json={"personality": "calm", "tone": "warm", "language": "auto"},
    )
    assert again.status_code == 200, again.text
    final = await client.get("/api/v1/ai/soul", headers=owner["headers"])
    assert final.json()["personality"] == "calm"

    invalid = await client.put(
        "/api/v1/ai/soul",
        headers=owner["headers"],
        json={"personality": "chaotic", "tone": "warm", "language": "auto"},
    )
    assert invalid.status_code in (400, 422)

    client.cookies.clear()
    unauthenticated = await client.get("/api/v1/ai/soul")
    assert unauthenticated.status_code == 401


async def test_headlines_and_today_tasks_briefing(client: AsyncClient, owner: dict) -> None:
    headlines = await client.get(
        "/api/v1/ai/briefing/headlines", headers=owner["headers"], params={"language": "bn-BD"}
    )
    assert headlines.status_code == 200, headlines.text
    body = headlines.json()
    assert body["items"], "test mode must return deterministic headlines"
    assert body["items"][0]["title"]
    assert body["cached"] is False

    today = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
    overdue_moment = today - timedelta(days=1)
    due = await client.post(
        "/api/v1/productivity/tasks",
        headers=owner["headers"],
        json={"title": "Vision briefing due task", "deadline": today.isoformat()},
    )
    assert due.status_code in (200, 201), due.text
    late = await client.post(
        "/api/v1/productivity/tasks",
        headers=owner["headers"],
        json={"title": "Vision briefing overdue task", "deadline": overdue_moment.isoformat()},
    )
    assert late.status_code in (200, 201), late.text

    tasks = await client.get("/api/v1/ai/briefing/tasks", headers=owner["headers"])
    assert tasks.status_code == 200, tasks.text
    rows = {row["title"]: row for row in tasks.json()}
    assert "Vision briefing due task" in rows
    assert rows["Vision briefing due task"]["overdue"] is False
    assert "Vision briefing overdue task" in rows
    assert rows["Vision briefing overdue task"]["overdue"] is True

    client.cookies.clear()
    unauthenticated = await client.get("/api/v1/ai/briefing/tasks")
    assert unauthenticated.status_code == 401
