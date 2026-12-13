"""Regression: error-mapping a streaming response must never crash the SSE
stream with httpx.ResponseNotRead (the live 'The stream failed.' bug)."""

from __future__ import annotations

import httpx
import pytest
from app.ai.providers.base import ProviderUnavailableError
from app.ai.providers.http import raise_for_streaming_response


async def test_streaming_error_response_maps_to_provider_error() -> None:
    response = httpx.Response(503, stream=httpx.ByteStream(b"upstream busy"))
    with pytest.raises(ProviderUnavailableError) as caught:
        await raise_for_streaming_response(response)
    assert "503" in str(caught.value)
    assert "upstream busy" in str(caught.value)


async def test_streaming_success_response_passes() -> None:
    response = httpx.Response(200, stream=httpx.ByteStream(b"data: {}"))
    await raise_for_streaming_response(response)  # must not raise
