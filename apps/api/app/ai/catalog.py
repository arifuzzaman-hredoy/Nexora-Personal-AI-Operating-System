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
}

CATALOG_META: dict[str, Any] = {
    "catalog": "nexora-2026-12",
    "pricing": "unset",
    "note": "Capabilities are conservative defaults; set prices before relying on cost budgets.",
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
            await db.scalars(
                select(AIModel.model_id).where(AIModel.provider_name == provider_name)
            )
        ).all()
    )
    created = 0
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
                tier=entry["tier"],
                is_default=entry.get("is_default", False),
                is_enabled=True,
                meta=dict(CATALOG_META),
            )
        )
        created += 1
    if created:
        await db.flush()
    return created
