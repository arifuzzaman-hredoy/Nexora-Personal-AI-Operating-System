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


class ProviderRegistry:
    """Immutable snapshot of instantiated providers and their enabled models."""

    def __init__(self, routes: list[Route]) -> None:
        self._routes = routes

    @property
    def routes(self) -> list[Route]:
        return list(self._routes)

    def is_empty(self) -> bool:
        return not self._routes

    @classmethod
    async def load(cls, db: AsyncSession, settings: Settings) -> ProviderRegistry:
        provider_rows = {
            row.name: row
            for row in (await db.scalars(select(AIProvider))).all()
        }
        model_rows = list(
            (
                await db.scalars(
                    select(AIModel).where(AIModel.is_enabled.is_(True)).order_by(AIModel.model_id)
                )
            ).all()
        )
        routes: list[Route] = []
        for model in model_rows:
            row = provider_rows.get(model.provider_name)
            if row is None or not row.is_enabled:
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
        return cls(routes)

    @staticmethod
    def _build(row: AIProvider, settings: Settings) -> Provider | None:
        timeout = settings.ai_request_timeout_seconds
        if row.name == "fake":
            return FakeProvider() if row.is_enabled else None
        if row.api_key_enc is None:
            return None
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
        logger.warning("provider_unknown", provider=row.name)
        return None

    # ---- selection -------------------------------------------------------
    def route(self, requested: str | None = None, tier: str = "standard") -> list[Route]:
        """Return an ordered fallback chain: requested model first, then tier order."""
        tier_order = {"fast": 0, "standard": 1, "reasoning": 2}
        preferred = tier_order.get(tier, 1)

        def matches(route: Route) -> bool:
            if not requested:
                return False
            name = route.model.qualified_name
            return requested in {name, route.model.model_id}

        ordered = sorted(
            self._routes,
            key=lambda route: (
                0 if matches(route) else 1,
                0 if route.model.is_default else 1,
                abs(tier_order.get(route.model.tier, 1) - preferred),
                route.model.qualified_name,
            ),
        )
        return ordered

    # ---- calls -----------------------------------------------------------
    async def complete(
        self,
        routes: list[Route],
        build: Callable[[AIModel], CompletionRequest],
        *,
        max_retries: int,
        sleep: Callable[[float], object] = asyncio.sleep,
    ) -> CompletionOutcome:
        """Try each route with bounded retries. Raises the last provider error."""
        if not routes:
            from app.ai.providers.base import ProviderNotConfiguredError

            raise ProviderNotConfiguredError("No AI provider is configured")

        attempts: list[Attempt] = []
        last_error: ProviderError | None = None
        for route in routes:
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
        from app.ai.providers.base import ProviderUnavailableError

        raise ProviderUnavailableError("All provider routes failed")

    async def stream(
        self, route: Route, request: CompletionRequest
    ) -> AsyncIterator[object]:
        async for chunk in route.provider.stream(request):
            yield chunk
