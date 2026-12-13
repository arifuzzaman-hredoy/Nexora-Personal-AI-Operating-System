"""Known model catalogue and synchronisation into ``ai.models``.

Capability numbers are conservative operational defaults, not vendor
guarantees. Prices are deliberately **unset** for third-party models: an
operator sets them through the API once they know their contracted rate, and
until then cost is reported as unknown instead of invented.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ai.models import AIModel

# tier: fast | standard | reasoning
# Phase 6: hosted candidates carry billing="free_tier" with NO verification
# timestamp — free-only routing refuses them until a live verify/benchmark
# succeeds. Local Ollama models are billing="free_local" (CPU-sized only).
MODEL_CATALOG: dict[str, list[dict[str, Any]]] = {
    "openai": [
        {
            "model_id": "gpt-5.1",
            "display_name": "GPT-5.1",
            "context_window": 128_000,
            "max_output": 16_384,
            "tier": "standard",
            "is_default": True,
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
        },
        {
            "model_id": "gpt-5-mini",
            "display_name": "GPT-5 mini",
            "context_window": 128_000,
            "max_output": 16_384,
            "tier": "fast",
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
        },
    ],
    "anthropic": [
        {
            "model_id": "claude-sonnet-4-5",
            "display_name": "Claude Sonnet 4.5",
            "context_window": 200_000,
            "max_output": 8_192,
            "tier": "standard",
            "is_default": True,
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
        },
        {
            "model_id": "claude-haiku-4-5",
            "display_name": "Claude Haiku 4.5",
            "context_window": 200_000,
            "max_output": 8_192,
            "tier": "fast",
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
        },
    ],
    "openai_compatible": [],
    "fake": [],
    "groq": [
        {
            "model_id": "llama-3.3-70b-versatile",
            "display_name": "Llama 3.3 70B Versatile (Groq free tier)",
            "context_window": 131_072,
            "max_output": 32_768,
            "tier": "standard",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "supports_reasoning": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Groq free dev tier; preferred strong/fast chat model when verified.",
        },
        {
            "model_id": "qwen/qwen3.8-27b",
            "display_name": "Qwen3.8 27B (Groq free tier)",
            "context_window": 131_072,
            "max_output": 32_768,
            "tier": "standard",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "supports_reasoning": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Live-verified 2026-12 on the vendor free dev tier (tool + JSON).",
        },
        {
            "model_id": "openai/gpt-oss-120b",
            "display_name": "GPT-OSS 120B (Groq free tier)",
            "context_window": 131_072,
            "max_output": 32_768,
            "tier": "reasoning",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "supports_reasoning": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Live-verified tool calling; reasoning-style output.",
        },
        {
            "model_id": "meta-llama/llama-4-scout-17b-16e-instruct",
            "display_name": "Llama 4 Scout (Groq free tier, vision)",
            "context_window": 131_072,
            "max_output": 16_384,
            "tier": "fast",
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Multimodal Scout on the Groq free dev tier; verify before routing.",
        },
        {
            "model_id": "openai/gpt-oss-20b",
            "display_name": "GPT-OSS 20B (Groq free tier)",
            "context_window": 131_072,
            "max_output": 16_384,
            "tier": "fast",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "supports_reasoning": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Vendor free dev tier; verify before routing.",
        },
        {
            "model_id": "whisper-large-v3-turbo",
            "display_name": "Whisper Large v3 Turbo (Groq, STT)",
            "context_window": 4_096,
            "max_output": 4_096,
            "tier": "fast",
            "supports_tools": False,
            "supports_vision": False,
            "supports_json": False,
            "supports_audio": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Speech-to-text endpoint; chat completion does not apply.",
        },
    ],
    "cerebras": [
        {
            "model_id": "llama-3.3-70b",
            "display_name": "Llama 3.3 70B (Cerebras free tier)",
            "context_window": 131_072,
            "max_output": 32_768,
            "tier": "standard",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Vendor free dev tier; unverified until key test.",
        },
        {
            "model_id": "qwen-3-32b",
            "display_name": "Qwen3 32B (Cerebras free tier)",
            "context_window": 131_072,
            "max_output": 32_768,
            "tier": "reasoning",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "supports_reasoning": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Unverified until key test.",
        },
    ],
    "openrouter": [
        {
            "model_id": "recursive/flint-v1.1:free",
            "display_name": "Flint v1.1 (OpenRouter free)",
            "context_window": 128_000,
            "max_output": 16_384,
            "tier": "standard",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Live-verified 2026-12 at $0 (tool + JSON supported).",
        },
        {
            "model_id": "meta/muse-ember-1.1:free",
            "display_name": "Muse Ember 1.1 (OpenRouter free)",
            "context_window": 200_000,
            "max_output": 16_384,
            "tier": "reasoning",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_reasoning": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Live-verified $0; reasoning tokens only on short prompts.",
        },
        {
            "model_id": "nvidia/nemotron-3.5-super-vl:free",
            "display_name": "Nemotron 3.5 Super VL (OpenRouter free)",
            "context_window": 256_000,
            "max_output": 16_384,
            "tier": "reasoning",
            "supports_tools": False,
            # The ``-vl`` suffix is a vision-language model; the Step 4 vision
            # endpoint may route still frames to it on the free slug only.
            "supports_vision": True,
            "supports_json": True,
            "supports_reasoning": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Listed free; verify before routing.",
        },
    ],
    "github_models": [
        {
            "model_id": "openai/gpt-4o-mini",
            "display_name": "GPT-4o mini (GitHub Models)",
            "context_window": 128_000,
            "max_output": 16_384,
            "tier": "fast",
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
            "supports_coding": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "GitHub Models free tier limits apply; unverified until token test.",
        }
    ],
    "huggingface": [
        {
            "model_id": "meta-llama/Llama-3.3-70B-Instruct",
            "display_name": "Llama 3.3 70B Instruct (HF Router)",
            "context_window": 131_072,
            "max_output": 8_192,
            "tier": "standard",
            "supports_tools": False,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "billing": "unknown",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "HF free credits vary; billing unknown until verified.",
        }
    ],
    "google_ai_studio": [
        {
            "model_id": "gemini-2.0-flash",
            "display_name": "Gemini 2.0 Flash (AI Studio free tier)",
            "context_window": 1_000_000,
            "max_output": 8192,
            "tier": "fast",
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
            "supports_coding": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Gemini API free tier reported by Google; unverified until key test.",
        },
        {
            "model_id": "gemini-2.5-flash",
            "display_name": "Gemini 2.5 Flash (AI Studio free tier)",
            "context_window": 1_000_000,
            "max_output": 65_536,
            "tier": "standard",
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
            "supports_coding": True,
            "supports_audio": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Gemini API free tier reported by Google; unverified until key test.",
        },
        {
            "model_id": "gemini-2.5-flash-lite",
            "display_name": "Gemini 2.5 Flash-Lite (AI Studio free tier)",
            "context_window": 1_000_000,
            "max_output": 65_536,
            "tier": "fast",
            "supports_tools": True,
            "supports_vision": True,
            "supports_json": True,
            "supports_coding": True,
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": False,
            "quota_note": "Unverified until key test.",
        },
    ],
    "ollama": [
        {
            "model_id": "llama3.2:3b",
            "display_name": "Llama 3.2 3B (local Ollama)",
            "context_window": 131_072,
            "max_output": 8_192,
            "tier": "fast",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "billing": "free_local",
            "hosting": "local",
            "is_enabled": True,
            "quota_note": (
                "CPU-sized for 6-core/15 GB host; download ~2 GB. "
                "Not installed by default."
            ),
        },
        {
            "model_id": "qwen2.5-coder:7b",
            "display_name": "Qwen2.5-Coder 7B (local Ollama)",
            "context_window": 32_768,
            "max_output": 8_192,
            "tier": "standard",
            "supports_tools": True,
            "supports_vision": False,
            "supports_json": True,
            "supports_coding": True,
            "billing": "free_local",
            "hosting": "local",
            "is_enabled": True,
            "quota_note": "CPU inference; run one local model at a time.",
        },
        {
            "model_id": "nomic-embed-text",
            "display_name": "Nomic Embed Text (local Ollama, embeddings)",
            "context_window": 8_192,
            "max_output": 8_192,
            "tier": "fast",
            "supports_tools": False,
            "supports_vision": False,
            "supports_json": False,
            "supports_embedding": True,
            "billing": "free_local",
            "hosting": "local",
            "is_enabled": True,
            "quota_note": "768-dim output; memory migration required before switching embeddings.",
        },
    ],
}

CATALOG_META: dict[str, Any] = {
    "catalog": "nexora-phase6-2026-12",
    "pricing": "unset",
    "note": (
        "Capabilities are conservative defaults; free-tier status is unverified "
        "until a live key test stamps last_verified_at. Set prices before "
        "relying on cost budgets."
    ),
}


async def sync_catalog(db: AsyncSession, provider_name: str) -> int:
    """Insert missing catalogue models for a provider. Returns rows created.

    Existing rows are left untouched so operator edits (prices, enablement)
    survive a restart.
    """
    entries = MODEL_CATALOG.get(provider_name, [])
    if not entries:
        return 0
    existing = set(
        (
            await db.scalars(select(AIModel.model_id).where(AIModel.provider_name == provider_name))
        ).all()
    )
    created = 0
    default_billing = "paid" if provider_name in ("openai", "anthropic") else "unknown"
    for entry in entries:
        if entry["model_id"] in existing:
            continue
        db.add(
            AIModel(
                provider_name=provider_name,
                model_id=entry["model_id"],
                display_name=entry["display_name"],
                context_window=entry["context_window"],
                max_output=entry["max_output"],
                supports_tools=entry["supports_tools"],
                supports_vision=entry["supports_vision"],
                supports_json=entry["supports_json"],
                supports_coding=entry.get("supports_coding", False),
                supports_reasoning=entry.get("supports_reasoning", False),
                supports_audio=entry.get("supports_audio", False),
                supports_embedding=entry.get("supports_embedding", False),
                billing=entry.get("billing", default_billing),
                hosting=entry.get("hosting", "hosted"),
                rate_limits=dict(entry.get("rate_limits") or {}),
                quota_note=entry.get("quota_note"),
                tier=entry["tier"],
                is_default=entry.get("is_default", False),
                is_enabled=entry.get("is_enabled", True),
                meta=dict(CATALOG_META),
            )
        )
        created += 1
    if created:
        await db.flush()
    return created
