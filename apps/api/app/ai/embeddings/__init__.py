"""Embedding providers: protocol, fake, OpenAI adapter, and safe switching."""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings.base import (
    EmbeddingAuthError,
    EmbeddingDimensionError,
    EmbeddingError,
    EmbeddingProvider,
    EmbeddingRateLimitError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
)
from app.ai.embeddings.fake import FakeEmbeddingProvider, validate_dimension
from app.ai.embeddings.openai import OpenAIEmbeddingProvider
from app.core.config import Settings
from app.core.crypto import SecretBox, SecretBoxError
from app.core.logging import get_logger
from app.modules.ai.models import AIProvider

logger = get_logger("nexora.ai.embeddings")

EMBEDDING_CONFIG_PROVIDER = "embedding_config"

ALLOWED_EMBEDDING_MODELS: dict[str, tuple[str, ...]] = {
    "fake": ("nexora-fake-embed-1",),
    "openai": ("text-embedding-3-small", "text-embedding-3-large"),
}

__all__ = [
    "ALLOWED_EMBEDDING_MODELS",
    "EMBEDDING_CONFIG_PROVIDER",
    "EmbeddingAuthError",
    "EmbeddingConfig",
    "EmbeddingDimensionError",
    "EmbeddingError",
    "EmbeddingProvider",
    "EmbeddingRateLimitError",
    "EmbeddingTimeoutError",
    "EmbeddingUnavailableError",
    "FakeEmbeddingProvider",
    "OpenAIEmbeddingProvider",
    "embedding_model_id",
    "get_embedding_provider",
    "read_embedding_config",
    "resolve_embedding_provider",
    "validate_dimension",
]


@dataclass(frozen=True, slots=True)
class EmbeddingConfig:
    provider: str
    model: str
    dimension: int


def _key_box(settings: Settings) -> SecretBox:
    return SecretBox.from_base64(settings.master_key.get_secret_value(), "ai_provider")


def get_embedding_provider(
    settings: Settings,
    *,
    provider_name: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
) -> EmbeddingProvider:
    """Return an embedding provider instance for the requested or configured backend."""
    active_provider = provider_name or settings.embedding_provider
    active_model = model or settings.embedding_model
    if active_provider == "openai":
        if not api_key or not api_key.strip():
            raise EmbeddingAuthError(
                "OpenAI embedding provider selected without a configured API key"
            )
        if active_model not in ALLOWED_EMBEDDING_MODELS["openai"]:
            active_model = ALLOWED_EMBEDDING_MODELS["openai"][0]
        return OpenAIEmbeddingProvider(
            api_key=api_key,
            model=active_model,
            base_url=base_url,
            dimension=settings.embedding_dimension,
            max_retries=max(1, settings.ai_max_retries + 1),
            timeout=settings.ai_request_timeout_seconds,
        )
    fake = FakeEmbeddingProvider(dimension=settings.embedding_dimension)
    if active_model and active_model in ALLOWED_EMBEDDING_MODELS["fake"]:
        fake.model = active_model
    return fake


async def read_embedding_config(db: AsyncSession, settings: Settings) -> EmbeddingConfig:
    """Read the persisted embedding config from ``ai.providers``, falling back to settings."""
    row = await db.get(AIProvider, EMBEDDING_CONFIG_PROVIDER)
    provider = settings.embedding_provider
    model = settings.embedding_model
    if row is not None and row.notes:
        try:
            payload = json.loads(row.notes)
            if isinstance(payload, dict):
                cand_provider = payload.get("provider")
                cand_model = payload.get("model")
                if cand_provider in ALLOWED_EMBEDDING_MODELS:
                    provider = cand_provider
                if (
                    isinstance(cand_model, str)
                    and cand_model in ALLOWED_EMBEDDING_MODELS.get(provider, ())
                ):
                    model = cand_model
                elif provider in ALLOWED_EMBEDDING_MODELS:
                    model = ALLOWED_EMBEDDING_MODELS[provider][0]
        except ValueError:
            logger.warning("embedding_config_invalid_json")
    return EmbeddingConfig(provider=provider, model=model, dimension=settings.embedding_dimension)


async def resolve_embedding_provider(
    db: AsyncSession, settings: Settings
) -> EmbeddingProvider:
    """Resolve the active embedding provider using DB-backed config and encrypted keys."""
    config = await read_embedding_config(db, settings)
    if config.provider == "openai":
        openai_row = await db.get(AIProvider, "openai")
        if openai_row is None or openai_row.api_key_enc is None:
            raise EmbeddingAuthError(
                "OpenAI API key is not configured; add it in Settings -> AI & Embeddings"
            )
        try:
            api_key = _key_box(settings).decrypt_text(
                openai_row.api_key_enc, associated_data=b"openai"
            )
        except SecretBoxError as exc:
            raise EmbeddingAuthError("Stored OpenAI API key could not be decrypted") from exc
        return get_embedding_provider(
            settings,
            provider_name="openai",
            model=config.model,
            api_key=api_key,
            base_url=openai_row.base_url,
        )
    return get_embedding_provider(settings, provider_name="fake", model=config.model)


def embedding_model_id(provider: EmbeddingProvider) -> str:
    return provider.model
