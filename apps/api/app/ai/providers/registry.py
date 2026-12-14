"""Provider construction, gating, routing and bounded retries."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.providers.anthropic import AnthropicProvider
from app.ai.providers.base import (
    CompletionRequest,
    CompletionResult,
    Provider,
    ProviderError,
)
from app.ai.providers.compat import (
    CerebrasProvider,
    GitHubModelsProvider,
    GoogleAIStudioProvider,
    GroqProvider,
    HuggingFaceProvider,
    OllamaProvider,
    OpenRouterProvider,
)
from app.ai.providers.fake import FakeProvider
from app.ai.providers.openai import OpenAICompatibleProvider, OpenAIProvider
from app.core.config import Settings
from app.core.crypto import SecretBox, SecretBoxError
from app.core.logging import get_logger
from app.modules.ai.models import AIModel, AIProvider

logger = get_logger("nexora.ai.providers")

UNPRICED = None


@dataclass(frozen=True, slots=True)
class Route:
    provider: Provider
    model: AIModel

    @property
    def provider_name(self) -> str:
        return self.provider.name


@dataclass(frozen=True, slots=True)
class Attempt:
    provider: str
    model_id: str
    error_code: str
    latency_ms: int


@dataclass
class CompletionOutcome:
    route: Route
    result: CompletionResult
    attempts: list[Attempt] = field(default_factory=list)
    latency_ms: int = 0


def fake_allowed(settings: Settings) -> bool:
    if settings.ai_provider_mode == "fake":
        return True
    if settings.ai_provider_mode == "live":
        return False
    return not settings.is_production


def _key_box(settings: Settings) -> SecretBox:
    return SecretBox.from_base64(settings.master_key.get_secret_value(), "ai_provider")


COMPAT_BUILDERS = {
    "groq": GroqProvider,
    "cerebras": CerebrasProvider,
    "openrouter": OpenRouterProvider,
    "huggingface": HuggingFaceProvider,
    "github_models": GitHubModelsProvider,
    "google_ai_studio": GoogleAIStudioProvider,
}


def _free_only_allows(model: AIModel, *, free_only: bool) -> bool:
    """Free-only gate: local-free always; hosted free-tier only when verified."""
    if not free_only:
        return True
    return model.is_verified_free


# Intelligence priority for known strong free-tier chat models (lower = first).
# Explicit requests and role-assignment chains still outrank this list; the
# free-only gate still filters candidates before any of this applies. Weak /
# tiny fallbacks rank last so they are used only when stronger models are
# rate-limited or unavailable.
_MODEL_PRIORITY: dict[str, int] = {
    "llama-3.3-70b-versatile": 0,
    # Gemini free tier is prioritized right after the strongest Groq chat
    # model so a Groq rate limit fails over to Google AI Studio instead of
    # burning down to weak OpenRouter free slugs.
    "gemini-2.5-flash": 1,
    "gemini-2.0-flash": 2,
    "meta-llama/llama-4-scout-17b-16e-instruct": 3,
    "qwen/qwen3.8-27b": 4,
    "gemini-2.5-flash-lite": 5,
    "llama-3.3-70b": 6,
    "qwen-3-32b": 7,
    "nvidia/nemotron-3.5-super-vl:free": 8,
    "openai/gpt-oss-120b": 9,
    "recursive/flint-v1.1:free": 10,
    "openai/gpt-oss-20b": 11,
}

# Removed for cause (observed live): Muse Ember burned 2k-4.3k slow reasoning
# tokens while hallucinating "Opening..." confirmations and failing planner
# JSON. It must never be routed again — not for tools, not for chat — even if
# a stale enabled row still exists in the models table.
REMOVED_MODEL_IDS = frozenset({"meta/muse-ember-1.1:free"})

_BROKEN_FOR_TOOLS = REMOVED_MODEL_IDS


def _model_priority(model: AIModel) -> int:
    return _MODEL_PRIORITY.get(model.model_id, 50)


class ProviderRegistry:
    """Immutable snapshot of instantiated providers and their enabled models."""

    def __init__(self, routes: list[Route], *, free_only: bool = False) -> None:
        self._routes = routes
        self.free_only = free_only

    @property
    def routes(self) -> list[Route]:
        return list(self._routes)

    def is_empty(self) -> bool:
        return not self._routes

    @classmethod
    async def load(cls, db: AsyncSession, settings: Settings) -> ProviderRegistry:
        provider_rows = {row.name: row for row in (await db.scalars(select(AIProvider))).all()}
        model_rows = list(
            (
                await db.scalars(
                    select(AIModel).where(AIModel.is_enabled.is_(True)).order_by(AIModel.model_id)
                )
            ).all()
        )
        routes: list[Route] = []
        for model in model_rows:
            if model.model_id in REMOVED_MODEL_IDS:
                continue
            row = provider_rows.get(model.provider_name)
            if row is None or not row.is_enabled:
                continue
            if settings.is_production and model.provider_name == "fake":
                # Never silently serve fake answers in production, even
                # though the seeded fake provider passes the free gate.
                continue
            if not _free_only_allows(model, free_only=settings.ai_free_only):
                # Paid, unknown-billing, or unverified free-tier: never routed
                # while free-only mode is on (no silent paid fallback, ever).
                continue
            provider = cls._build(row, settings)
            if provider is not None:
                routes.append(Route(provider=provider, model=model))
        if not routes and fake_allowed(settings):
            # Guarantee a usable path in development even before seeding succeeds.
            fake_model = next(
                (model for model in model_rows if model.provider_name == "fake"), None
            )
            if fake_model is not None:
                routes.append(Route(provider=FakeProvider(), model=fake_model))
        return cls(routes, free_only=settings.ai_free_only)

    @staticmethod
    def _build(row: AIProvider, settings: Settings) -> Provider | None:
        timeout = settings.ai_request_timeout_seconds
        if row.name == "fake":
            return FakeProvider() if row.is_enabled else None
        if row.name == "ollama":
            # Local inference needs no key; an operator key is simply unused.
            return OllamaProvider(
                base_url=row.base_url, timeout=max(timeout, 120.0)
            )
        if row.api_key_enc is None:
            # Deployment fallback: keys supplied via environment (headless host).
            env_key = settings.provider_env_key(row.name)
            if env_key is None:
                return None
            api_key = env_key
        else:
            try:
                api_key = _key_box(settings).decrypt_text(
                    row.api_key_enc, associated_data=row.name.encode("utf-8")
                )
            except SecretBoxError:
                logger.warning("provider_key_unreadable", provider=row.name)
                return None
        if row.name == "openai":
            return OpenAIProvider(api_key, base_url=row.base_url, timeout=timeout)
        if row.name == "anthropic":
            return AnthropicProvider(api_key, base_url=row.base_url, timeout=timeout)
        if row.name == "openai_compatible":
            if not row.base_url:
                return None
            return OpenAICompatibleProvider(api_key, base_url=row.base_url, timeout=timeout)
        builder = COMPAT_BUILDERS.get(row.name)
        if builder is not None:
            return builder(api_key, base_url=row.base_url, timeout=timeout)
        logger.warning("provider_unknown", provider=row.name)
        return None

    # ---- selection -------------------------------------------------------
    def route(
        self,
        requested: str | None = None,
        tier: str = "standard",
        *,
        preferred: list[str] | None = None,
        needs_tools: bool = False,
        needs_json: bool = False,
        needs_vision: bool = False,
        needs_coding: bool = False,
        needs_reasoning: bool = False,
        needs_audio: bool = False,
    ) -> list[Route]:
        """Ordered fallback chain.

        Priority: free-only gate → capability fit (narrows only when some
        route fits) → explicit request → role assignment chain (``preferred``
        qualified names, in order) → default model → tier distance.
        Paid/unverified models never appear while ``free_only`` is set,
        even if an assignment names them (assignments are suggestions only).
        """
        tier_order = {"fast": 0, "standard": 1, "reasoning": 2}
        preferred_tier = tier_order.get(tier, 1)
        chain_rank = {name: i for i, name in enumerate(preferred or [])}

        candidates = [
            route
            for route in self._routes
            if route.model.model_id not in REMOVED_MODEL_IDS
            and _free_only_allows(route.model, free_only=self.free_only)
        ]

        def capable(route: Route) -> bool:
            model = route.model
            if needs_tools and model.model_id in _BROKEN_FOR_TOOLS:
                return False
            if needs_tools and not model.supports_tools:
                return False
            if needs_json and not model.supports_json:
                return False
            if needs_vision and not model.supports_vision:
                return False
            if needs_coding and not model.supports_coding:
                return False
            if needs_reasoning and not model.supports_reasoning:
                return False
            return not (needs_audio and not model.supports_audio)

        fitted = [route for route in candidates if capable(route)]
        if fitted:
            candidates = fitted

        def matches(route: Route) -> bool:
            if not requested:
                return False
            name = route.model.qualified_name
            return requested in {name, route.model.model_id}

        def sort_key(route: Route) -> tuple[int, int, int, int, int, str]:
            return (
                0 if matches(route) else 1,
                chain_rank.get(route.model.qualified_name, len(chain_rank) + 1),
                _model_priority(route.model),
                0 if route.model.is_default else 1,
                abs(tier_order.get(route.model.tier, 1) - preferred_tier),
                route.model.qualified_name,
            )

        return sorted(candidates, key=sort_key)

    # ---- calls -----------------------------------------------------------
    async def complete(
        self,
        routes: list[Route],
        build: Callable[[AIModel], CompletionRequest],
        *,
        max_retries: int,
        sleep: Callable[[float], object] = asyncio.sleep,
    ) -> CompletionOutcome:
        """Try each route with bounded retries. Raises the last provider error.

        Defense in depth: while free-only mode is on, a paid/unverified route
        handed in by any caller is skipped (recorded as PAID_PROVIDER_BLOCKED)
        and never invoked — paid fallback is impossible, not just unpreferred.
        """
        if not routes:
            from app.ai.providers.base import ProviderNotConfiguredError

            raise ProviderNotConfiguredError("No AI provider is configured")

        attempts: list[Attempt] = []
        last_error: ProviderError | None = None
        blocked_paid = 0
        for route in routes:
            if not _free_only_allows(route.model, free_only=self.free_only):
                blocked_paid += 1
                attempts.append(
                    Attempt(
                        provider=route.provider_name,
                        model_id=route.model.model_id,
                        error_code="PAID_PROVIDER_BLOCKED",
                        latency_ms=0,
                    )
                )
                continue
            for attempt in range(max_retries + 1):
                started = time.perf_counter()
                try:
                    result = await route.provider.complete(build(route.model))
                    return CompletionOutcome(
                        route=route,
                        result=result,
                        attempts=attempts,
                        latency_ms=int((time.perf_counter() - started) * 1000),
                    )
                except ProviderError as exc:
                    last_error = exc
                    attempts.append(
                        Attempt(
                            provider=route.provider_name,
                            model_id=route.model.model_id,
                            error_code=exc.code,
                            latency_ms=int((time.perf_counter() - started) * 1000),
                        )
                    )
                    if not exc.retryable or attempt == max_retries:
                        break
                    delay = exc.retry_after if exc.retry_after is not None else 0.25 * (2**attempt)
                    await sleep(min(max(delay, 0.0), 5.0))  # type: ignore[misc]
        if last_error is not None:
            raise last_error
        if blocked_paid == len(routes):
            from app.ai.providers.base import ProviderNotConfiguredError

            raise ProviderNotConfiguredError(
                "Free-only mode: no verified free/local model available "
                "(PAID_PROVIDER_BLOCKED); paid fallback is disabled"
            )
        from app.ai.providers.base import ProviderUnavailableError

        raise ProviderUnavailableError("All provider routes failed")

    async def stream(self, route: Route, request: CompletionRequest) -> AsyncIterator[object]:
        if not _free_only_allows(route.model, free_only=self.free_only):
            from app.ai.providers.base import ProviderNotConfiguredError

            raise ProviderNotConfiguredError(
                "Paid provider blocked by free-only mode (PAID_PROVIDER_BLOCKED)"
            )
        async for chunk in route.provider.stream(request):
            yield chunk
