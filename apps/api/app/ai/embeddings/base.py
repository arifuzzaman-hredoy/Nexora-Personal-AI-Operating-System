"""Embedding provider protocol.

Mirrors the chat provider protocol: a small surface with typed inputs so the
memory layer never knows which vendor produced a vector. Only the deterministic
fake provider is implemented in Phase 3; a real provider plugs into the same
protocol later.

Dimension is part of the provider contract and is validated against
``Settings.embedding_dimension`` before any vector is written, so a provider that
returns the wrong width cannot silently poison the index.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


class EmbeddingError(Exception):
    """Base class for embedding failures."""


class EmbeddingDimensionError(EmbeddingError):
    """The provider returned vectors of the wrong width."""


@runtime_checkable
class EmbeddingProvider(Protocol):
    model: str
    dimension: int

    async def embed(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_one(self, text: str) -> list[float]:
        """Embed a single string (default implementation)."""
        return (await self.embed([text]))[0]
