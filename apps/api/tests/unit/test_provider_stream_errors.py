"""Regression: error-mapping a streaming response must never crash the SSE
stream with httpx.ResponseNotRead (the live 'The stream failed.' bug)."""

from __future__ import annotations

import httpx
import pytest
from app.ai.providers.base import ChatMessage, CompletionRequest, ProviderUnavailableError
from app.ai.providers.compat import GoogleAIStudioProvider
from app.ai.providers.http import raise_for_streaming_response


def _gemini_provider(payload: dict) -> GoogleAIStudioProvider:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    return GoogleAIStudioProvider(
        "test-key-portable",
        transport=httpx.MockTransport(handler),
    )


def _planner_request() -> CompletionRequest:
    return CompletionRequest(
        model="gemini-2.5-flash",
        messages=(ChatMessage(role="user", content="Open Docker Desktop."),),
        json_mode=True,
    )


async def test_gemini_complete_joins_content_parts() -> None:
    provider = _gemini_provider(
        {
            "model": "gemini-2.5-flash",
            "choices": [
                {
                    "message": {
                        "content": [
                            {"type": "text", "text": '{"intent": "chat", '},
                            {"type": "text", "text": '"steps": []}'},
                        ]
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 7},
        }
    )
    result = await provider.complete(_planner_request())
    assert result.text == '{"intent": "chat", "steps": []}'


async def test_gemini_complete_empty_choices_is_empty_text_not_bad_response() -> None:
    # An empty completion must fail over cleanly (planner PLAN_INVALID retry
    # drops the route) instead of aborting the chain as PROVIDER_BAD_RESPONSE.
    provider = _gemini_provider({"model": "gemini-2.5-flash", "choices": []})
    result = await provider.complete(_planner_request())
    assert result.text == ""
    assert result.tool_calls == ()


async def test_streaming_error_response_maps_to_provider_error() -> None:
    response = httpx.Response(503, stream=httpx.ByteStream(b"upstream busy"))
    with pytest.raises(ProviderUnavailableError) as caught:
        await raise_for_streaming_response(response)
    assert "503" in str(caught.value)
    assert "upstream busy" in str(caught.value)


async def test_streaming_success_response_passes() -> None:
    response = httpx.Response(200, stream=httpx.ByteStream(b"data: {}"))
    await raise_for_streaming_response(response)  # must not raise
