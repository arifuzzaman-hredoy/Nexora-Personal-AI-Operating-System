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

from typing import Any

from app.ai.providers.openai import OpenAICompatibleProvider


class _CompatBase(OpenAICompatibleProvider):
    """Shared constructor: vendor default base URL, overridable per-row."""

    default_base_url = ""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str | None = None,
        timeout: float = 60.0,
        transport: Any = None,
    ) -> None:
        super().__init__(
            api_key,
            base_url=base_url or self.default_base_url,
            timeout=timeout,
            transport=transport,
        )


class GroqProvider(_CompatBase):
    name = "groq"
    default_base_url = "https://api.groq.com/openai/v1"


class CerebrasProvider(_CompatBase):
    name = "cerebras"
    default_base_url = "https://api.cerebras.ai/v1"


class OpenRouterProvider(_CompatBase):
    name = "openrouter"
    default_base_url = "https://openrouter.ai/api/v1"

    def _headers(self) -> dict[str, str]:  # attribution headers recommended by OpenRouter
        headers = super()._headers()
        headers["HTTP-Referer"] = "https://nexora.local"
        headers["X-Title"] = "NEXORA"
        return headers


class HuggingFaceProvider(_CompatBase):
    name = "huggingface"
    default_base_url = "https://router.huggingface.co/v1"


class GitHubModelsProvider(_CompatBase):
    name = "github_models"
    default_base_url = "https://models.github.ai/inference"


class GoogleAIStudioProvider(_CompatBase):
    """Gemini via Google's OpenAI-compatible endpoint.

    JSON mode goes through ``response_format={"type": "json_object"}`` — the
    OpenAI-surface equivalent of the native API's
    ``generationConfig.responseMimeType="application/json"``. Some Gemini
    responses still arrive markdown-fenced or as content-part lists; the
    shared parser (``_content_text`` + ``parse_plan`` fence stripping)
    normalizes both, and empty completions fail over to the next route.
    """

    name = "google_ai_studio"
    default_base_url = "https://generativelanguage.googleapis.com/v1beta/openai"


class OllamaProvider(OpenAICompatibleProvider):
    """Local Ollama server (OpenAI-compatible ``/v1`` surface). No key needed."""

    name = "ollama"

    def __init__(
        self,
        api_key: str = "ollama",
        *,
        base_url: str | None = None,
        timeout: float = 120.0,
        transport: Any = None,
    ) -> None:
        super().__init__(
            api_key or "ollama",
            base_url=base_url or "http://127.0.0.1:11434/v1",
            timeout=timeout,
            transport=transport,
        )
