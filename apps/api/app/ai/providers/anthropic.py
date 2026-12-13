"""Anthropic Messages API adapter."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.providers.base import (
    ChatMessage,
    CompletionRequest,
    CompletionResult,
    Provider,
    ProviderBadResponseError,
    StreamChunk,
    ToolCall,
    Usage,
    parse_tool_arguments,
)
from app.ai.providers.http import (
    raise_for_provider_response,
    raise_for_streaming_response,
    translate_transport_error,
)
from app.ai.providers.sse import iter_sse

DEFAULT_BASE_URL = "https://api.anthropic.com"
API_VERSION = "2023-06-01"


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str | None = None,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Anthropic provider requires an API key")
        self._api_key = api_key
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._timeout = timeout
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(self._timeout, connect=5.0),
            transport=self._transport,
        )

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }

    @staticmethod
    def _tools(request: CompletionRequest) -> list[dict[str, Any]] | None:
        if not request.tools:
            return None
        return [tool.as_anthropic() for tool in request.tools]

    def _system_and_messages(
        self, messages: tuple[ChatMessage, ...]
    ) -> tuple[str | None, list[dict[str, Any]]]:
        system_parts: list[str] = []
        converted: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "system":
                system_parts.append(message.content)
                continue
            if message.role == "tool":
                blocks: list[dict[str, Any]] = [
                    {
                        "type": "tool_result",
                        "tool_use_id": message.tool_call_id or "",
                        "content": message.content,
                    }
                ]
                role = "user"
            elif message.role == "assistant":
                blocks = []
                if message.content:
                    blocks.append({"type": "text", "text": message.content})
                blocks.extend(
                    {
                        "type": "tool_use",
                        "id": call.id,
                        "name": call.name,
                        "input": call.arguments,
                    }
                    for call in message.tool_calls
                )
                role = "assistant"
            else:
                blocks = [{"type": "text", "text": message.content}]
                if message.image_url and message.image_url.startswith("data:"):
                    header, _, payload = message.image_url.partition(",")
                    media_type = header.removeprefix("data:").split(";")[0] or "image/png"
                    blocks = [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": payload,
                            },
                        },
                        *blocks,
                    ]
                role = "user"

            if converted and converted[-1]["role"] == role:
                converted[-1]["content"].extend(blocks)
            else:
                converted.append({"role": role, "content": blocks})
        return ("\n\n".join(system_parts) if system_parts else None), converted

    def _body(self, request: CompletionRequest, *, stream: bool) -> dict[str, Any]:
        system, messages = self._system_and_messages(request.messages)
        body: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens or 4096,
            "messages": messages,
            "temperature": request.temperature,
        }
        if system:
            body["system"] = system
        tools = self._tools(request)
        if tools:
            body["tools"] = tools
        if stream:
            body["stream"] = True
        return body

    async def complete(self, request: CompletionRequest) -> CompletionResult:
        try:
            async with self._client() as client:
                response = await client.post(
                    "/v1/messages", headers=self._headers(), json=self._body(request, stream=False)
                )
        except httpx.HTTPError as exc:
            raise translate_transport_error(exc) from exc
        raise_for_provider_response(response)
        try:
            data = response.json()
            text_parts: list[str] = []
            calls: list[ToolCall] = []
            for block in data.get("content") or []:
                if block.get("type") == "text":
                    text_parts.append(block.get("text") or "")
                elif block.get("type") == "tool_use":
                    calls.append(
                        ToolCall(
                            id=block.get("id") or f"toolu_{uuid.uuid4().hex[:12]}",
                            name=block.get("name", ""),
                            arguments=parse_tool_arguments(block.get("input")),
                        )
                    )
            usage = data.get("usage") or {}
            return CompletionResult(
                text="".join(text_parts),
                tool_calls=tuple(calls),
                usage=Usage(
                    prompt_tokens=int(usage.get("input_tokens") or 0),
                    completion_tokens=int(usage.get("output_tokens") or 0),
                ),
                finish_reason=data.get("stop_reason"),
                model=data.get("model"),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderBadResponseError("malformed Anthropic response") from exc

    async def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]:
        blocks: dict[int, dict[str, Any]] = {}
        usage = Usage()
        try:
            async with (
                self._client() as client,
                client.stream(
                    "POST",
                    "/v1/messages",
                    headers=self._headers(),
                    json=self._body(request, stream=True),
                ) as response,
            ):
                await raise_for_streaming_response(response)
                async for _event, data in iter_sse(response):
                    try:
                        payload = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    kind = payload.get("type")
                    if kind == "message_start":
                        start_usage = (payload.get("message") or {}).get("usage") or {}
                        usage = Usage(
                            prompt_tokens=int(start_usage.get("input_tokens") or 0),
                            completion_tokens=int(start_usage.get("output_tokens") or 0),
                        )
                    elif kind == "content_block_start":
                        block = payload.get("content_block") or {}
                        if block.get("type") == "tool_use":
                            blocks[int(payload.get("index") or 0)] = {
                                "id": block.get("id") or f"toolu_{uuid.uuid4().hex[:12]}",
                                "name": block.get("name", ""),
                                "json": "",
                            }
                    elif kind == "content_block_delta":
                        delta = payload.get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield StreamChunk(text=delta["text"])
                        elif delta.get("type") == "input_json_delta":
                            entry = blocks.setdefault(
                                int(payload.get("index") or 0),
                                {"id": f"toolu_{uuid.uuid4().hex[:12]}", "name": "", "json": ""},
                            )
                            entry["json"] += delta.get("partial_json") or ""
                    elif kind == "message_delta":
                        output = (payload.get("usage") or {}).get("output_tokens")
                        if output is not None:
                            usage = Usage(
                                prompt_tokens=usage.prompt_tokens,
                                completion_tokens=int(output),
                            )
                    elif kind == "message_stop":
                        break
            calls = tuple(
                ToolCall(
                    id=entry["id"],
                    name=entry["name"],
                    arguments=parse_tool_arguments(entry["json"] or "{}"),
                )
                for _, entry in sorted(blocks.items())
            )
            yield StreamChunk(tool_calls=calls, usage=usage, done=True)
        except httpx.HTTPError as exc:
            raise translate_transport_error(exc) from exc
