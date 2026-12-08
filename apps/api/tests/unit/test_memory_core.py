"""Unit tests for the Phase 3 memory core: fake embedding, categories, ingestion."""

from __future__ import annotations

import math

import pytest
from app.ai.embeddings.base import EmbeddingDimensionError
from app.ai.embeddings.fake import FakeEmbeddingProvider, validate_dimension
from app.modules.memory import categories
from app.modules.memory.documents import (
    UnsupportedFormat,
    chunk_text,
    extract_text,
    media_type_for,
)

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
