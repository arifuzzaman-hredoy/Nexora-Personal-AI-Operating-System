"""Vision latency budgets: a hung free provider must fail over fast (audit fix)."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

from app.ai import vision


class _SlowProvider:
    def __init__(self, api_key: str, *, timeout: float = 60.0) -> None:
        self._api_key = api_key

    async def complete(self, request):  # test double
        await asyncio.sleep(60)
        raise AssertionError("slow provider should have been cancelled by wait_for")


async def test_vision_curated_fallback_budget_bounds_hung_provider(monkeypatch) -> None:
    monkeypatch.setattr(vision, "_CURATED_ATTEMPT_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(vision, "_CURATED_TOTAL_BUDGET_SECONDS", 1.0)

    async def no_registry_routes(*_args, **_kwargs):
        return None

    monkeypatch.setattr(vision, "_try_registry_routes", no_registry_routes)
    monkeypatch.setattr(vision, "COMPAT_BUILDERS", {"groq": _SlowProvider})

    settings = SimpleNamespace(
        env="production",
        ai_provider_mode="live",
        ai_max_retries=0,
        ai_request_timeout_seconds=60,
        is_production=True,
        provider_env_key=lambda _name: "test-key",
    )
    image = vision.ParsedImage(
        data=b"\x89PNG\r\n\x1a\n",
        media_type="image/png",
        data_url="data:image/png;base64,iVBORw0KGgo=",
    )

    started = time.monotonic()
    outcome = await vision.analyze_image(
        None,  # db unused: registry step is patched out
        settings,
        image=image,
        prompt="What is this?",
        source="camera",
        language="en-US",
    )
    elapsed = time.monotonic() - started

    assert outcome.mode == "mock"
    assert outcome.provider == "mock"
    assert elapsed < 5.0  # hung provider abandoned, honest mock returned fast
