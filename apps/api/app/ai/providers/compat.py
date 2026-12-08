"""OpenAI-compatible hosted free-tier + local adapters (Phase 6).

These providers all speak (mostly) the OpenAI Chat Completions dialect, so
they reuse :class:`OpenAICompatibleProvider` with vendor default base URLs.
No adapter is *live* until an operator stores a key (encrypted, Settings UI)
and a verification/benchmark succeeds — the registry records models as
``billing='free_tier', last_verified_at=NULL`` until then, and free-only mode
refuses to route to unverified models. Ollama is local: no key required and
prompts never leave the machine (binary absent on this host until installed).
"""

from __future__ import annotations

from app.ai.providers.openai import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    name = "groq"

    def __init__(self, api_key: str, *, base_url: str | None = None, timeout: float = 60.0, transport=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(
            api_key,
            base_url=base_url or "https://api.groq.com/openai/v1",
            timeout=timeout,
            transport=transport,
        )


class CerebrasProvider(OpenAICompatibleProvider):
    name = "cerebras"

    def __init__(self, api_key: str, *, base_url: str | None = None, timeout: float = 60.0, transport=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(
            api_key,
            base_url=base_url or "https://api.cerebras.ai/v1",
            timeout=timeout,
            transport=transport,
        )


class OpenRouterProvider(OpenAICompatibleProvider):
    name = "openrouter"

    def __init__(self, api_key: str, *, base_url: str | None = None, timeout: float = 60.0, transport=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(
            api_key,
            base_url=base_url or "https://openrouter.ai/api/v1",
            timeout=timeout,
            transport=transport,
        )

    def _headers(self) -> dict[str, str]:  # attribution headers recommended by OpenRouter
        headers = super()._headers()
        headers["HTTP-Referer"] = "https://nexora.local"
        headers["X-Title"] = "NEXORA"
        return headers


class HuggingFaceProvider(OpenAICompatibleProvider):
    name = "huggingface"

    def __init__(self, api_key: str, *, base_url: str | None = None, timeout: float = 60.0, transport=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(
            api_key,
            base_url=base_url or "https://router.huggingface.co/v1",
            timeout=timeout,
            transport=transport,
        )


class GitHubModelsProvider(OpenAICompatibleProvider):
    name = "github_models"

    def __init__(self, api_key: str, *, base_url: str | None = None, timeout: float = 60.0, transport=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(
            api_key,
            base_url=base_url or "https://models.github.ai/inference",
            timeout=timeout,
            transport=transport,
        )


class GoogleAIStudioProvider(OpenAICompatibleProvider):
    name = "google_ai_studio"

    def __init__(self, api_key: str, *, base_url: str | None = None, timeout: float = 60.0, transport=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(
            api_key,
            base_url=base_url or "https://generativelanguage.googleapis.com/v1beta/openai",
            timeout=timeout,
            transport=transport,
        )


class OllamaProvider(OpenAICompatibleProvider):
    """Local Ollama server (OpenAI-compatible ``/v1`` surface). No key needed."""

    name = "ollama"

    def __init__(self, api_key: str = "ollama", *, base_url: str | None = None, timeout: float = 120.0, transport=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(
            api_key or "ollama",
            base_url=base_url or "http://127.0.0.1:11434/v1",
            timeout=timeout,
            transport=transport,
        )
