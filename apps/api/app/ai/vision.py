"""Still-frame vision analysis for the Jarvis camera / screen-share controls.

Privacy and cost invariants enforced here:

* Only a single explicit frame (base64 or data URL) is accepted. Nothing is
  written to disk and no frame is retained after the request.
* Decoded size is capped at 4 MiB and the media type is sniffed from the
  magic bytes (PNG / JPEG / WEBP) — a declared type can never smuggle a
  different payload past validation.
* Routing honours ``AI_FREE_ONLY``: registry routes must be verified-free
  (plus an explicit billing belt-and-braces check), and the curated env-key
  fallback list contains only vendor free-tier vision endpoints (Groq free
  dev tier, Google AI Studio free tier, OpenRouter ``:free`` slugs, GitHub
  Models free tier), never a paid model.
* In test / fake mode the answer is a deterministic local description so the
  whole pipeline (usage row, audit row, UI) runs offline at $0.00. When no
  live free route answers, an honestly labelled deterministic mock is
  returned instead of an error — still $0.00, never a paid call.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import re
import time
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.providers.base import (
    ChatMessage,
    CompletionRequest,
    Provider,
    ProviderError,
    Usage,
)
from app.ai.providers.registry import COMPAT_BUILDERS, ProviderRegistry, fake_allowed
from app.core.config import Settings
from app.core.errors import ValidationFailed
from app.core.logging import get_logger

logger = get_logger("nexora.ai.vision")

MAX_IMAGE_BYTES = 4 * 1024 * 1024
DEFAULT_PROMPT = "Describe what you see and help the user."
FAKE_MODEL_ID = "nexora-fake-vision-1"

# Hard latency budgets (audit fix): a hung/rate-limited free provider must
# never stall the Jarvis UI for minutes of sequential 60s attempts. Bounds
# are module constants so tests can shrink them.
_REGISTRY_BUDGET_SECONDS = 35.0
_CURATED_ATTEMPT_TIMEOUT_SECONDS = 15.0
_CURATED_TOTAL_BUDGET_SECONDS = 45.0

VisionSource = Literal["camera", "screen"]
VisionLanguage = Literal["auto", "bn-BD", "en-US"]
VisionMode = Literal["live", "fake", "mock"]

_DATA_URL_RE = re.compile(r"^data:(image/(?:png|jpeg|jpg|webp));base64,([A-Za-z0-9+/=\s]+)$")
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class ParsedImage:
    data: bytes
    media_type: str
    data_url: str

    @property
    def size_bytes(self) -> int:
        return len(self.data)


@dataclass(frozen=True, slots=True)
class VisionOutcome:
    analysis: str
    provider: str
    model_id: str
    mode: VisionMode
    usage: Usage
    latency_ms: int


def _sniff_media_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def parse_image(value: str) -> ParsedImage:
    """Decode and validate a raw-base64 or data-URL image (never persisted)."""
    text = value.strip()
    declared: str | None = None
    match = _DATA_URL_RE.match(text)
    if text.startswith("data:"):
        if match is None:
            raise ValidationFailed(
                "image_base64 data URL must be image/png, image/jpeg or image/webp base64",
                code="INVALID_IMAGE",
            )
        declared = match.group(1).lower()
        if declared == "image/jpg":
            declared = "image/jpeg"
        text = match.group(2)
    payload = _WHITESPACE_RE.sub("", text)
    if not payload:
        raise ValidationFailed("image_base64 must not be empty", code="INVALID_IMAGE")
    # Reject oversized payloads before decoding them into memory.
    if len(payload) > ((MAX_IMAGE_BYTES + 2) // 3) * 4:
        raise ValidationFailed(
            "image exceeds the 4 MB limit",
            code="IMAGE_TOO_LARGE",
        )
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationFailed(
            "image_base64 is not valid base64",
            code="INVALID_IMAGE",
        ) from exc
    if not raw:
        raise ValidationFailed("image_base64 must not be empty", code="INVALID_IMAGE")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValidationFailed(
            "image exceeds the 4 MB limit",
            code="IMAGE_TOO_LARGE",
        )
    media_type = _sniff_media_type(raw)
    if media_type is None:
        raise ValidationFailed(
            "unsupported image type; send a PNG, JPEG or WEBP image",
            code="UNSUPPORTED_IMAGE_TYPE",
        )
    if declared is not None and declared != media_type:
        raise ValidationFailed(
            "image data URL type does not match the image bytes",
            code="INVALID_IMAGE",
        )
    canonical = base64.b64encode(raw).decode("ascii")
    return ParsedImage(
        data=raw,
        media_type=media_type,
        data_url=f"data:{media_type};base64,{canonical}",
    )


def _language_instruction(language: str) -> str:
    if language == "bn-BD":
        return "Reply in Bengali (Bangladesh)."
    if language == "en-US":
        return "Reply in English (United States)."
    return "Reply in the language of the user's prompt, defaulting to English."


def deterministic_analysis(
    *, source: str, language: str, prompt: str, image: ParsedImage, mode: VisionMode
) -> str:
    """Deterministic fake/mock description (tests and offline fallback)."""
    label = "fake vision" if mode == "fake" else "offline preview"
    detail = f"{image.media_type}, {image.size_bytes} bytes"
    source_label = "screen share" if source == "screen" else "camera"
    if language == "bn-BD":
        return (
            f"[{label}] এটি একটি {source_label} ফ্রেম ({detail})। "
            f"আপনার নির্দেশ ছিল: “{prompt}”। "
            "পরীক্ষা মোডে কোনো আসল ছবি বিশ্লেষণ করা হয়নি; "
            "লাইভ মোডে একটি ফ্রি ভিশন মডেল এই ফ্রেমটি বর্ণনা করবে।"
        )
    return (
        f"[{label}] Received a {source_label} frame ({detail}). "
        f"Your instruction was: \"{prompt}\". "
        "No real image analysis was performed in this mode; "
        "in live mode a free-tier vision model describes the frame."
    )


def _usage_for(analysis: str, prompt: str, image: ParsedImage) -> Usage:
    return Usage(
        prompt_tokens=max(1, len(prompt) // 4) + 256,
        completion_tokens=max(1, len(analysis) // 4),
    )


def _build_request(
    model_id: str, *, prompt: str, language: str, image: ParsedImage
) -> CompletionRequest:
    system = (
        "You are NEXORA's vision. Describe only what is visible in the still "
        "image the user captured. Be direct and helpful; do not invent "
        f"details that are not visible. {_language_instruction(language)}"
    )
    user = ChatMessage(role="user", content=prompt, image_url=image.data_url)
    return CompletionRequest(
        model=model_id,
        messages=(ChatMessage(role="system", content=system), user),
        temperature=0.2,
        max_tokens=1024,
    )


# Curated free-only fallbacks, used when the provider/model rows are not
# (yet) enabled+verified in the registry — e.g. a headless deploy carrying
# only env keys. Every entry is a vendor free-tier vision endpoint; no paid
# model id can appear here, and ``AI_FREE_ONLY`` gating upstream stays final.
_CURATED_FREE_VISION: tuple[tuple[str, str], ...] = (
    ("groq", "meta-llama/llama-4-scout-17b-16e-instruct"),
    ("google_ai_studio", "gemini-2.5-flash-lite"),
    ("google_ai_studio", "gemini-2.5-flash"),
    ("openrouter", "nvidia/nemotron-3.5-super-vl:free"),
    ("github_models", "openai/gpt-4o-mini"),
)


def _is_free_route(provider_name: str, model_id: str, billing: str) -> bool:
    return billing in {"free_local", "free_tier"} or model_id.endswith(":free")


async def _try_registry_routes(
    db: AsyncSession,
    settings: Settings,
    *,
    prompt: str,
    language: str,
    image: ParsedImage,
) -> VisionOutcome | None:
    registry = await ProviderRegistry.load(db, settings)
    routes = [
        route
        for route in registry.route(needs_vision=True)
        if route.provider_name != "fake"
        and _is_free_route(route.provider_name, route.model.model_id, route.model.billing)
    ]
    if not routes:
        return None
    started = time.perf_counter()
    try:
        outcome = await registry.complete(
            routes,
            lambda model: _build_request(
                model.model_id, prompt=prompt, language=language, image=image
            ),
            max_retries=settings.ai_max_retries,
        )
    except ProviderError as exc:
        logger.warning("vision_registry_failed", error_code=exc.code)
        return None
    text = (outcome.result.text or "").strip()
    if not text:
        return None
    return VisionOutcome(
        analysis=text,
        provider=outcome.route.provider_name,
        model_id=outcome.route.model.model_id,
        mode="live",
        usage=outcome.result.usage,
        latency_ms=outcome.latency_ms or int((time.perf_counter() - started) * 1000),
    )


async def _try_curated_free(
    settings: Settings,
    *,
    prompt: str,
    language: str,
    image: ParsedImage,
) -> VisionOutcome | None:
    deadline = time.monotonic() + _CURATED_TOTAL_BUDGET_SECONDS
    for provider_name, model_id in _CURATED_FREE_VISION:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            logger.warning("vision_curated_budget_exhausted")
            break
        api_key = settings.provider_env_key(provider_name)
        builder = COMPAT_BUILDERS.get(provider_name)
        if not api_key or builder is None:
            continue
        provider: Provider = builder(
            api_key, timeout=settings.ai_request_timeout_seconds
        )
        started = time.perf_counter()
        try:
            result = await asyncio.wait_for(
                provider.complete(
                    _build_request(
                        model_id, prompt=prompt, language=language, image=image
                    )
                ),
                timeout=min(_CURATED_ATTEMPT_TIMEOUT_SECONDS, remaining),
            )
        except TimeoutError:
            logger.warning("vision_curated_timeout", provider=provider_name)
            continue
        except ProviderError as exc:
            logger.warning(
                "vision_curated_failed", provider=provider_name, error_code=exc.code
            )
            continue
        text = (result.text or "").strip()
        if not text:
            continue
        return VisionOutcome(
            analysis=text,
            provider=provider_name,
            model_id=model_id,
            mode="live",
            usage=result.usage,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
    return None


async def analyze_image(
    db: AsyncSession,
    settings: Settings,
    *,
    image: ParsedImage,
    prompt: str,
    source: VisionSource,
    language: VisionLanguage,
) -> VisionOutcome:
    """Analyze one explicit still frame. Never persists the image itself."""
    clean_prompt = prompt.strip() or DEFAULT_PROMPT
    is_fake = (
        settings.env == "test"
        or settings.ai_provider_mode == "fake"
        or (
            fake_allowed(settings)
            and settings.ai_provider_mode != "live"
            and not settings.is_production
            and settings.provider_env_key("groq") is None
            and settings.provider_env_key("openrouter") is None
            and settings.provider_env_key("google_ai_studio") is None
        )
    )
    if is_fake:
        analysis = deterministic_analysis(
            source=source,
            language=language,
            prompt=clean_prompt,
            image=image,
            mode="fake",
        )
        return VisionOutcome(
            analysis=analysis,
            provider="fake",
            model_id=FAKE_MODEL_ID,
            mode="fake",
            usage=_usage_for(analysis, clean_prompt, image),
            latency_ms=0,
        )

    try:
        outcome = await asyncio.wait_for(
            _try_registry_routes(
                db, settings, prompt=clean_prompt, language=language, image=image
            ),
            timeout=_REGISTRY_BUDGET_SECONDS,
        )
    except TimeoutError:
        logger.warning("vision_registry_timeout")
        outcome = None
    if outcome is None:
        outcome = await _try_curated_free(
            settings, prompt=clean_prompt, language=language, image=image
        )
    if outcome is not None:
        return outcome

    # No free live route answered: honestly-labelled deterministic fallback.
    logger.warning("vision_no_live_route", source=source, language=language)
    analysis = deterministic_analysis(
        source=source,
        language=language,
        prompt=clean_prompt,
        image=image,
        mode="mock",
    )
    return VisionOutcome(
        analysis=analysis,
        provider="mock",
        model_id=FAKE_MODEL_ID,
        mode="mock",
        usage=_usage_for(analysis, clean_prompt, image),
        latency_ms=0,
    )
