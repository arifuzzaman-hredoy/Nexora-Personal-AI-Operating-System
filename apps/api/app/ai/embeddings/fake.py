"""Deterministic offline embedding provider.

Not a mock: it satisfies the same protocol a real provider would and produces
normalized, reproducible vectors. Similar texts share tokens and therefore land
close in cosine space, which is enough to exercise the real retrieval, ranking,
dedup and eval paths with no network and no API key.

Implementation is feature hashing over lower-cased word tokens: each token's
SHA-256 selects a bucket and a sign; the vector is L2-normalized. Determinism is
guaranteed by hashing only, so eval results are stable across runs and machines.
"""

from __future__ import annotations

import hashlib
import math
import re

from app.ai.embeddings.base import EmbeddingDimensionError, EmbeddingProvider

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class FakeEmbeddingProvider(EmbeddingProvider):
    model = "nexora-fake-embed-1"

    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            tokens = ["__empty__"]
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] & 1 == 0 else -1.0
            vector[bucket] += sign
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    async def embed_one(self, text: str) -> list[float]:
        return self._embed(text)


def validate_dimension(provider: EmbeddingProvider, vectors: list[list[float]]) -> None:
    """Reject vectors whose width does not match the provider contract."""
    for vector in vectors:
        if len(vector) != provider.dimension:
            raise EmbeddingDimensionError(
                f"embedding dimension {len(vector)} != {provider.dimension}"
            )
