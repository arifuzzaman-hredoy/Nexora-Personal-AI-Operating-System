"""OpenAI Chat Completions adapter (also the base for compatible endpoints)."""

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

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str | None = None,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("OpenAI provider requires an API key")
        self._api_key = api_key
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._timeout = timeout
        self._transport = transport

    # ---- request mapping -------------------------------------------------
    def _headers(self) -> dict[str, str]:
        return {
            "authorization": f"Bearer {self._api_key}",
            "content-type": "application/json",
        }

    def _messages(self, messages: tuple[ChatMessage, ...]) -> list[dict[str, Any]]:
        payload: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "tool":
                payload.append(
                    {
                        "role": "tool",
                        "tool_call_id": message.tool_call_id or "",
                        "content": message.content,
                    }
                )
                continue
            content: str | list[dict[str, Any]] = message.content
            if message.image_url:
                # OpenAI multimodal shape (also spoken by Groq, OpenRouter,
                # Google AI Studio's OpenAI surface and GitHub Models).
                content = [
                    {"type": "text", "text": message.content},
                    {"type": "image_url", "image_url": {"url": message.image_url}},
                ]
            item: dict[str, Any] = {"role": message.role, "content": content}
            if message.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments, separators=(",", ":")),
                        },
                    }
                    for call in message.tool_calls
                ]
            payload.append(item)
        return payload

    def _content_text(self, raw: Any) -> str:
        """Normalize message content across vendors (Gemini/OpenRouter may
        return text as a list of content parts instead of a plain string)."""
        if isinstance(raw, str):
            return raw
        if isinstance(raw, list):
            parts: list[str] = []
            for part in raw:
                if (
                    isinstance(part, dict)
                    and isinstance(part.get("text"), str)
                    and part.get("type") in (None, "text", "output_text")
                ):
                    parts.append(part["text"])
            return "".join(parts)
        return ""

    def _body(self, request: CompletionRequest, *, stream: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": self._messages(request.messages),
            "temperature": request.temperature,
        }
        if request.max_tokens is not None:
            body["max_tokens"] = request.max_tokens
        if request.tools:
            body["tools"] = [tool.as_openai() for tool in request.tools]
        if request.json_mode:
            body["response_format"] = {"type": "json_object"}
        if stream:
            body["stream"] = True
            body["stream_options"] = {"include_usage": True}
        return body

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(self._timeout, connect=5.0),
            transport=self._transport,
        )

    # ---- non-streaming ---------------------------------------------------
    async def complete(self, request: CompletionRequest) -> CompletionResult:
        try:
            async with self._client() as client:
                response = await client.post(
                    "/chat/completions",
                    headers=self._headers(),
                    json=self._body(request, stream=False),
                )
        except httpx.HTTPError as exc:
            raise translate_transport_error(exc) from exc
        raise_for_provider_response(response)
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ProviderBadResponseError("malformed OpenAI response")
            choices = data.get("choices") or []
            usage = data.get("usage") or {}
            if not choices:
                # Vendor returned an empty completion (safety filter or a
                # degenerate free-tier response). Surface it as an empty
                # text result so the planner's PLAN_INVALID retry drops this
                # route and fails over cleanly to the next free model,
                # instead of aborting the whole chain as BAD_RESPONSE.
                return CompletionResult(
                    text="",
                    tool_calls=(),
                    usage=Usage(
                        prompt_tokens=int(usage.get("prompt_tokens") or 0),
                        completion_tokens=int(usage.get("completion_tokens") or 0),
                    ),
                    finish_reason=None,
                    model=data.get("model"),
                )
            choice = choices[0] if isinstance(choices[0], dict) else {}
            message = choice.get("message") or {}
            tool_calls = tuple(
                ToolCall(
                    id=call.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                    name=(call.get("function") or {}).get("name", ""),
                    arguments=parse_tool_arguments((call.get("function") or {}).get("arguments")),
                )
                for call in message.get("tool_calls") or []
                if isinstance(call, dict)
            )
            return CompletionResult(
                text=self._content_text(message.get("content")),
                tool_calls=tool_calls,
                usage=Usage(
                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                ),
                finish_reason=choice.get("finish_reason"),
                model=data.get("model"),
            )
        except ProviderBadResponseError:
            raise
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderBadResponseError("malformed OpenAI response") from exc

    # ---- streaming -------------------------------------------------------
    async def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]:
        tool_acc: dict[int, dict[str, str]] = {}
        usage: Usage | None = None
        try:
            async with (
                self._client() as client,
                client.stream(
                    "POST",
                    "/chat/completions",
                    headers=self._headers(),
                    json=self._body(request, stream=True),
                ) as response,
            ):
                await raise_for_streaming_response(response)
                async for _event, data in iter_sse(response):
                    if data == "[DONE]":
                        break
                    try:
                        payload = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    raw_usage = payload.get("usage")
                    if raw_usage:
                        usage = Usage(
                            prompt_tokens=int(raw_usage.get("prompt_tokens") or 0),
                            completion_tokens=int(raw_usage.get("completion_tokens") or 0),
                        )
                    for choice in payload.get("choices") or []:
                        delta = choice.get("delta") or {}
                        text = self._content_text(delta.get("content"))
                        for raw_call in delta.get("tool_calls") or []:
                            index = int(raw_call.get("index") or 0)
                            entry = tool_acc.setdefault(
                                index, {"id": "", "name": "", "arguments": ""}
                            )
                            if raw_call.get("id"):
                                entry["id"] = raw_call["id"]
                            function = raw_call.get("function") or {}
                            if function.get("name"):
                                entry["name"] += function["name"]
                            if function.get("arguments"):
                                entry["arguments"] += function["arguments"]
                        if text:
                            yield StreamChunk(text=text)
            calls = tuple(
                ToolCall(
                    id=entry["id"] or f"call_{uuid.uuid4().hex[:12]}",
                    name=entry["name"],
                    arguments=parse_tool_arguments(entry["arguments"] or "{}"),
                )
                for _, entry in sorted(tool_acc.items())
            )
            yield StreamChunk(tool_calls=calls, usage=usage, done=True)
        except httpx.HTTPError as exc:
            raise translate_transport_error(exc) from exc


class OpenAICompatibleProvider(OpenAIProvider):
    """Any endpoint speaking the OpenAI chat-completions dialect."""

    name = "openai_compatible"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(api_key, base_url=base_url, timeout=timeout, transport=transport)
