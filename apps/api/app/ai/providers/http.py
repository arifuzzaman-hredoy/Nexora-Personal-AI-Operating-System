"""Shared HTTP failure mapping for provider adapters."""

from __future__ import annotations

import httpx

from app.ai.providers.base import (
    ProviderAuthError,
    ProviderBadResponseError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)


def raise_for_provider_response(response: httpx.Response) -> None:
    if response.is_success:
        return
    detail = response.text[:300]
    status = response.status_code
    message = f"provider returned HTTP {status}: {detail}"
    if status in (401, 403):
        raise ProviderAuthError(message)
    if status == 429:
        retry_after = response.headers.get("retry-after")
        try:
            delay = float(retry_after) if retry_after else None
        except ValueError:
            delay = None
        raise ProviderRateLimitError(message, retry_after=delay)
    if status in (408, 409, 425, 500, 502, 503, 504):
        raise ProviderUnavailableError(message)
    raise ProviderBadResponseError(message)


def translate_transport_error(exc: httpx.HTTPError) -> Exception:
    if isinstance(exc, httpx.TimeoutException):
        return ProviderTimeoutError("provider request timed out")
    if isinstance(exc, httpx.TransportError):
        return ProviderUnavailableError(f"provider transport error: {type(exc).__name__}")
    return ProviderUnavailableError(f"provider request failed: {type(exc).__name__}")
