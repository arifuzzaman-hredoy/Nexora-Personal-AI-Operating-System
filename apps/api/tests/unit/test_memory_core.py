"""Unit tests for the Phase 3 memory core: fake embedding, categories, ingestion."""

from __future__ import annotations

import json
import math
from decimal import Decimal

import httpx
import pytest
from app.ai.embeddings import (
    EmbeddingAuthError,
    EmbeddingDimensionError,
    EmbeddingRateLimitError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
    OpenAIEmbeddingProvider,
    get_embedding_provider,
)
from app.ai.embeddings.fake import FakeEmbeddingProvider, validate_dimension
from app.core.config import get_settings
from app.modules.memory import categories
from app.modules.memory.documents import (
    UnsupportedFormat,
    chunk_text,
    extract_text,
    media_type_for,
)
from app.modules.memory.models import MemoryItem
from app.modules.memory.search import MemorySearchResult, render_context

# ---------------------------------------------------------------------------
# Fake embedding provider
# ---------------------------------------------------------------------------


async def test_fake_embedding_is_deterministic() -> None:
    provider = FakeEmbeddingProvider()
    first = await provider.embed_one("dark theme editor")
    second = await provider.embed_one("dark theme editor")
    assert first == second
    assert len(first) == provider.dimension


async def test_fake_embedding_is_l2_normalized() -> None:
    provider = FakeEmbeddingProvider(dimension=64)
    vector = await provider.embed_one("some meaningful personal fact")
    norm = math.sqrt(sum(value * value for value in vector))
    assert abs(norm - 1.0) < 1e-6


async def test_fake_embedding_respects_configured_dimension() -> None:
    provider = FakeEmbeddingProvider(dimension=16)
    vectors = await provider.embed(["alpha", "beta"])
    assert len(vectors) == 2
    assert all(len(vector) == 16 for vector in vectors)


async def test_fake_embedding_returns_valid_vector_for_blank_text() -> None:
    provider = FakeEmbeddingProvider(dimension=32)
    vector = await provider.embed_one("   ")
    assert len(vector) == 32
    assert all(value == 0.0 or value > 0 for value in vector)


def test_validate_dimension_rejects_wrong_width() -> None:
    provider = FakeEmbeddingProvider(dimension=8)
    with pytest.raises(EmbeddingDimensionError):
        validate_dimension(provider, [[0.0] * 4])


def test_validate_dimension_accepts_matching_width() -> None:
    provider = FakeEmbeddingProvider(dimension=8)
    validate_dimension(provider, [[0.0] * 8, [1.0] * 8])


# ---------------------------------------------------------------------------
# Memory category vocabulary
# ---------------------------------------------------------------------------


def test_memory_categories_are_extensible_vocabulary() -> None:
    assert "personal" in categories.DEFAULT_CATEGORIES
    assert "decisions" in categories.DEFAULT_CATEGORIES
    assert "general" in categories.DEFAULT_CATEGORIES
    assert set(categories.SOURCE_TYPES) >= {"user", "ai", "import", "integration", "document"}
    assert set(categories.VERIFICATION_STATUSES) == {
        "unverified",
        "confirmed",
        "disputed",
        "rejected",
    }
    assert set(categories.SENSITIVITY_LEVELS) == {"normal", "private", "sensitive"}
    assert set(categories.MEMORY_STATUSES) == {"active", "archived", "deleted"}
    assert "contradicts" in categories.RELATION_TYPES


# ---------------------------------------------------------------------------
# Document ingestion helpers
# ---------------------------------------------------------------------------


def test_chunk_text_short_input_is_single_chunk() -> None:
    assert chunk_text("hello world", size=500) == ["hello world"]


def test_chunk_text_normalizes_whitespace_and_splits_long_text() -> None:
    text = "word " * 400  # ~2000 chars > size=500
    chunks = chunk_text(text, size=500, overlap=80)
    assert len(chunks) > 1
    assert all(chunk == " ".join(chunk.split()) for chunk in chunks)
    assert all(chunk for chunk in chunks)


def test_chunk_text_empty_input_yields_no_chunks() -> None:
    assert chunk_text("") == []


def test_media_type_for_extensions() -> None:
    assert media_type_for("notes.pdf") == "application/pdf"
    assert media_type_for("notes.docx") == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert media_type_for("notes.txt") == "text/plain"
    assert media_type_for("notes.md") == "text/markdown"
    assert media_type_for("notes.csv") == "text/csv"
    assert media_type_for("notes.json") == "application/json"
    assert media_type_for("notes.xyz") == "application/octet-stream"


def test_extract_text_supports_plain_text() -> None:
    assert extract_text("notes.txt", "text/plain", b"hello memory") == [("hello memory", None)]


def test_extract_text_rejects_unsupported_media_type() -> None:
    with pytest.raises(UnsupportedFormat):
        extract_text("notes.exe", "application/x-msdownload", b"MZ\x90\x00")


# ---------------------------------------------------------------------------
# OpenAI embedding adapter & provider switching (MockTransport, offline)
# ---------------------------------------------------------------------------


def test_openai_embedding_requires_non_blank_key() -> None:
    with pytest.raises(EmbeddingAuthError):
        OpenAIEmbeddingProvider(api_key="   ", dimension=384)


async def test_openai_embedding_sends_dimensions_and_validates_width() -> None:
    seen_payload: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_payload.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"data": [{"embedding": [0.1] * 384}]},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAIEmbeddingProvider(
        api_key="sk-test-12345678",
        model="text-embedding-3-small",
        dimension=384,
        client=client,
    )
    vec = await provider.embed_one("hello world")
    assert len(vec) == 384
    assert seen_payload["dimensions"] == 384
    assert seen_payload["model"] == "text-embedding-3-small"
    await client.aclose()


async def test_openai_embedding_rejects_wrong_dimension() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"embedding": [0.1] * 128}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAIEmbeddingProvider(
        api_key="sk-test-12345678",
        model="text-embedding-3-small",
        dimension=384,
        client=client,
    )
    with pytest.raises(EmbeddingDimensionError):
        await provider.embed_one("hello")
    await client.aclose()


async def test_openai_embedding_maps_auth_rate_limit_timeout_and_5xx() -> None:
    # 401 -> EmbeddingAuthError (no retry)
    client_401 = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(401, text="unauthorized"))
    )
    p401 = OpenAIEmbeddingProvider(api_key="sk-bad", dimension=384, client=client_401)
    with pytest.raises(EmbeddingAuthError):
        await p401.embed_one("x")
    await client_401.aclose()

    # 429 -> EmbeddingRateLimitError after bounded retries
    calls = 0

    def rate_handler(_r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"retry-after": "0"}, text="rate limited")

    client_429 = httpx.AsyncClient(transport=httpx.MockTransport(rate_handler))
    p429 = OpenAIEmbeddingProvider(
        api_key="sk-test", dimension=384, max_retries=2, client=client_429
    )
    with pytest.raises(EmbeddingRateLimitError):
        await p429.embed_one("x")
    assert calls == 2
    await client_429.aclose()

    # Timeout -> EmbeddingTimeoutError
    def timeout_handler(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    client_to = httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler))
    p_to = OpenAIEmbeddingProvider(
        api_key="sk-test", dimension=384, max_retries=1, client=client_to
    )
    with pytest.raises(EmbeddingTimeoutError):
        await p_to.embed_one("x")
    await client_to.aclose()

    # 503 -> EmbeddingUnavailableError
    client_503 = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(503, text="down"))
    )
    p_503 = OpenAIEmbeddingProvider(
        api_key="sk-test", dimension=384, max_retries=1, client=client_503
    )
    with pytest.raises(EmbeddingUnavailableError):
        await p_503.embed_one("x")
    await client_503.aclose()


def test_get_embedding_provider_switches_safely() -> None:
    settings = get_settings()
    fake = get_embedding_provider(settings)
    assert isinstance(fake, FakeEmbeddingProvider)
    assert fake.dimension == settings.embedding_dimension

    with pytest.raises(EmbeddingAuthError):
        get_embedding_provider(settings, provider_name="openai")

    openai_p = get_embedding_provider(
        settings,
        provider_name="openai",
        model="text-embedding-3-large",
        api_key="sk-test-key",
    )
    assert isinstance(openai_p, OpenAIEmbeddingProvider)
    assert openai_p.model == "text-embedding-3-large"
    assert openai_p.dimension == settings.embedding_dimension


def test_render_context_preserves_provenance() -> None:
    item = MemoryItem(
        user_id=None,
        category="academic",
        kind="fact",
        content="Exam is on Friday",
        content_redacted="Exam is on Friday",
        source_type="document",
        source_ref="syllabus.pdf#page=2",
        verification_status="unverified",
        confidence=Decimal("0.65"),
    )
    rendered = render_context(
        [
            MemorySearchResult(
                item=item, score=0.82, matched_by="both", vector_sim=0.8, keyword_rank=0.9
            )
        ]
    )
    assert "src=document" in rendered
    assert "ref=syllabus.pdf#page=2" in rendered
    assert "unverified" in rendered
