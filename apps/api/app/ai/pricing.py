"""Token cost arithmetic.

Prices are stored per million tokens. Unknown prices return ``None`` rather than
a fabricated zero so callers can warn that a model is unpriced.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.ai.providers.base import Usage
from app.modules.ai.models import AIModel

_MILLION = Decimal("1000000")
_SIX_PLACES = Decimal("0.000001")


def calculate_cost(model: AIModel | None, usage: Usage) -> Decimal | None:
    if model is None:
        return None
    # A verified free tier costs exactly zero by definition; reporting that as
    # "unpriced" was misleading and made free-only runs look unaccounted.
    if model.billing in ("free_tier", "free_local"):
        return Decimal("0.000000")
    if model.input_cost_per_mtok is None or model.output_cost_per_mtok is None:
        return None
    cost = (
        Decimal(usage.prompt_tokens) * Decimal(model.input_cost_per_mtok)
        + Decimal(usage.completion_tokens) * Decimal(model.output_cost_per_mtok)
    ) / _MILLION
    return cost.quantize(_SIX_PLACES, rounding=ROUND_HALF_UP)


def zero_if_unknown(value: Decimal | None) -> Decimal:
    return value if value is not None else Decimal("0")
