"""Provider-independent chat completions: types, protocol, and error taxonomy.

Every adapter implements the same small surface so the orchestrator never knows
which vendor answered. Streaming and non-streaming share the request type.

The design goal is *graceful failure*: adapters raise one of the
:class:`ProviderError` subclasses below, the router retries only when it is safe
(rate limit, timeout, 5xx), and the fallback chain can move to another model.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None
    # Optional image for multimodal requests (Step 4 vision). Stored as a
    # canonical ``data:<media-type>;base64,...`` URL in memory only; adapters
    # render it in their vendor-native multimodal shape.
    image_url: str | None = None


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]

    def as_openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def as_anthropic(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters,
        }


@dataclass(frozen=True, slots=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
        )


@dataclass(frozen=True, slots=True)
class CompletionRequest:
    model: str
    messages: tuple[ChatMessage, ...]
    tools: tuple[ToolSpec, ...] = ()
    temperature: float = 0.0
    max_tokens: int | None = None
    json_mode: bool = False

    def token_estimate(self) -> int:
        """Rough pre-flight estimate (4 chars per token) for budget checks."""
        chars = sum(len(message.content) for message in self.messages)
        # An attached image is a fixed, provider-side cost — never price it by
        # its base64 length (that would inflate estimates by megabytes).
        chars += sum(1024 for message in self.messages if message.image_url)
        chars += sum(len(json.dumps(tool.parameters)) for tool in self.tools)
        return max(1, chars // 4)


@dataclass(frozen=True, slots=True)
class CompletionResult:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = field(default_factory=Usage)
    finish_reason: str | None = None
    model: str | None = None


@dataclass(frozen=True, slots=True)
class StreamChunk:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage | None = None
    done: bool = False


class ProviderError(Exception):
    """Base class for provider failures. ``retryable`` drives the retry policy."""

    code: str = "PROVIDER_ERROR"
    retryable: bool = False
    status_code: int | None = None

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ProviderAuthError(ProviderError):
    code = "PROVIDER_AUTH"


class ProviderRateLimitError(ProviderError):
    code = "PROVIDER_RATE_LIMIT"
    retryable = True


class ProviderTimeoutError(ProviderError):
    code = "PROVIDER_TIMEOUT"
    retryable = True


class ProviderUnavailableError(ProviderError):
    code = "PROVIDER_UNAVAILABLE"
    retryable = True


class ProviderBadResponseError(ProviderError):
    code = "PROVIDER_BAD_RESPONSE"


class ProviderNotConfiguredError(ProviderError):
    code = "PROVIDER_NOT_CONFIGURED"


@runtime_checkable
class Provider(Protocol):
    """The contract every adapter (including the fake) satisfies."""

    name: str

    async def complete(self, request: CompletionRequest) -> CompletionResult: ...

    def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]: ...


def parse_tool_arguments(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    """Parse model-supplied arguments. A model may return malformed JSON."""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProviderBadResponseError("model returned invalid tool-call JSON") from exc
    if not isinstance(parsed, dict):
        raise ProviderBadResponseError("tool-call arguments must be a JSON object")
    return parsed
