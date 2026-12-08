"""Embedding providers: protocol, fake, and the factory."""

from __future__ import annotations

from app.ai.embeddings.base import (
    EmbeddingDimensionError,
    EmbeddingError,
    EmbeddingProvider,
)
from app.ai.embeddings.fake import FakeEmbeddingProvider
from app.core.config import Settings

__all__ = [
    "EmbeddingDimensionError",
    "EmbeddingError",
    "EmbeddingProvider",
    "FakeEmbeddingProvider",
    "get_embedding_provider",
]


def get_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Return the active embedding provider.

    Only the deterministic fake exists in Phase 3. A real provider (e.g. OpenAI)
    will be selected here once configured; until then the fake is always safe and
    offline. The returned provider's ``dimension`` is matched to the settings.
    """
    return FakeEmbeddingProvider(dimension=settings.embedding_dimension)


def embedding_model_id(provider: EmbeddingProvider) -> str:
    return provider.model
