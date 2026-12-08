"""OpenAI embedding provider: REST adapter behind the embedding protocol.

Implements the same :class:`EmbeddingProvider` surface as the deterministic fake,
so the memory layer never knows which vendor produced a vector. The adapter talks
to the OpenAI ``/embeddings`` REST endpoint over ``httpx`` (already a dependency)
and adds the failure handling the memory write path requires:

* bounded retries with exponential backoff (honouring ``Retry-After`` on 429),
* explicit timeouts,
* ``EmbeddingDimensionError`` when a vector width does not match the configured
  ``Settings.embedding_dimension`` (a wrong-width vector must never be written),
* typed errors mapped onto the embedding error taxonomy.

Safe switching: the provider is only selected when
``Settings.embedding_provider == "openai"`` and a key is supplied; without a key
the factory falls back to the offline fake. The provider identity
(``provider.model``) is recorded per memory row, and retrieval filters by that
identity before any distance computation, so vectors from different models can
never be mixed in one query.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.ai.embeddings.base import (
    EmbeddingAuthError,
    EmbeddingDimensionError,
    EmbeddingError,
    EmbeddingProvider,
    EmbeddingRateLimitError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
)
from app.core.logging import get_logger

logger = get_logger("nexora.ai.embeddings.openai")

DEFAULT_BASE_URL = "https://api.openai.com/v1"

#: Default vector widths per well-known embedding model. An explicit
#: ``dimension`` argument always wins (it mirrors ``Settings.embedding_dimension``).
EMBEDDING_MODEL_DIMENSIONS: dict[str, int] = {
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-ada-002": 1536,
}


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """Embedding adapter for OpenAI-family ``/embeddings`` endpoints."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "text-embedding-3-small",
        base_url: str | None = None,
        dimension: int | None = None,
        max_retries: int = 3,
        timeout: float = 30.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise EmbeddingAuthError("OpenAI embedding API key is required")
        self.model = model
        self.api_key = api_key
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        fallback_dimension = EMBEDDING_MODEL_DIMENSIONS.get(model, 0)
        self.dimension = dimension if dimension is not None else fallback_dimension
        if self.dimension <= 0:
            raise EmbeddingDimensionError(f"unknown embedding dimension for model {model}")
        self._max_retries = max(1, max_retries)
        self._timeout = timeout
        self._client = client

    @property
    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout)
        return self._client

    async def _sleep(self, seconds: float) -> None:
        await asyncio.sleep(min(max(seconds, 0.0), 8.0))

    def _retryable(self, error: EmbeddingError) -> bool:
        return isinstance(
            error, (EmbeddingUnavailableError, EmbeddingRateLimitError, EmbeddingTimeoutError)
        )

    def _backoff(self, error: EmbeddingError, attempt: int) -> float:
        if isinstance(error, EmbeddingRateLimitError) and error.retry_after is not None:
            return min(max(float(error.retry_after), 0.0), 8.0)
        return min(0.5 * (2**attempt), 8.0)

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.is_success:
            return
        status = response.status_code
        if status in (401, 403):
            raise EmbeddingAuthError(f"Embedding provider authentication failed (HTTP {status})")
        if status == 429:
            retry_after: float | None = None
            header = response.headers.get("retry-after")
            if header is not None:
                try:
                    retry_after = float(header)
                except ValueError:
                    retry_after = None
            raise EmbeddingRateLimitError(
                "Embedding provider rate-limited the request", retry_after=retry_after
            )
        if status in (408, 500, 502, 503, 504):
            raise EmbeddingUnavailableError(
                f"Embedding provider temporarily unavailable (HTTP {status})"
            )
        raise EmbeddingError(f"Embedding provider returned HTTP {status}")

    async def _request(self, payload: dict[str, Any]) -> httpx.Response:
        last_error: EmbeddingError | None = None
        for attempt in range(self._max_retries):
            try:
                response = await self._http.post(
                    f"{self.base_url}/embeddings",
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                )
                self._raise_for_status(response)
                return response
            except httpx.TimeoutException:
                error: EmbeddingError = EmbeddingTimeoutError("embedding provider timed out")
            except httpx.HTTPError as exc:
                error = EmbeddingUnavailableError(
                    f"embedding provider transport error: {type(exc).__name__}"
                )
            except EmbeddingError as exc:
                error = exc
            last_error = error
            if attempt < self._max_retries - 1 and self._retryable(error):
                await self._sleep(self._backoff(error, attempt))
                continue
            raise error
        if last_error is not None:
            raise last_error
        raise EmbeddingUnavailableError("embedding provider unavailable")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        payload: dict[str, Any] = {"model": self.model, "input": list(texts)}
        # OpenAI v3 embedding models support native Matryoshka dimension reduction,
        # allowing them to target the repository's fixed vector(384) column safely.
        if self.model.startswith("text-embedding-3-") and self.dimension > 0:
            payload["dimensions"] = self.dimension
        response = await self._request(payload)
        try:
            body = response.json()
        except ValueError as exc:  # pragma: no cover - defensive
            raise EmbeddingUnavailableError("embedding provider returned invalid JSON") from exc
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list) or len(data) != len(texts):
            raise EmbeddingUnavailableError("embedding provider returned an unexpected payload")
        vectors: list[list[float]] = []
        for _index, row in enumerate(data):
            vector = row.get("embedding") if isinstance(row, dict) else None
            if not isinstance(vector, list) or len(vector) != self.dimension:
                raise EmbeddingDimensionError(
                    f"embedding dimension {len(vector) if isinstance(vector, list) else 0}"
                    f" != {self.dimension}"
                )
            vectors.append([float(value) for value in vector])
        return vectors

    async def embed_one(self, text: str) -> list[float]:
        return (await self.embed([text]))[0]


def embed_dimension(provider: EmbeddingProvider) -> int:
    """Return the provider's vector width, failing closed on unknown models."""
    if provider.dimension <= 0:
        raise EmbeddingError(f"unknown embedding dimension for provider {provider.model}")
    return provider.dimension
