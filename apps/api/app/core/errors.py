"""Error taxonomy and HTTP handlers producing a single response envelope:

    {"error": {"code": "...", "message": "...", "request_id": "...", "details": {...}}}
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.ai.embeddings.base import (
    EmbeddingAuthError,
    EmbeddingDimensionError,
    EmbeddingError,
    EmbeddingRateLimitError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
)
from app.core.logging import get_logger, request_id_var

logger = get_logger("nexora.errors")


class AppError(Exception):
    """Base class for expected, user-facing failures."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "BAD_REQUEST"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details or {}


class ValidationFailed(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "VALIDATION_ERROR"


class Unauthenticated(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "UNAUTHENTICATED"


class PermissionDenied(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "FORBIDDEN"


class NotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "NOT_FOUND"


class Conflict(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "CONFLICT"


class RateLimited(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "RATE_LIMITED"

    def __init__(self, retry_after: int, *, message: str = "Too many requests") -> None:
        super().__init__(message, details={"retry_after": retry_after})
        self.retry_after = retry_after


class DependencyUnavailable(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "DEPENDENCY_UNAVAILABLE"


def _envelope(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id_var.get(),
            "details": details or {},
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        headers: dict[str, str] = {}
        if isinstance(exc, RateLimited):
            headers["Retry-After"] = str(exc.retry_after)
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(exc.code, exc.message, exc.details),
            headers=headers,
        )

    @app.exception_handler(EmbeddingError)
    async def _handle_embedding_error(_request: Request, exc: EmbeddingError) -> JSONResponse:
        if isinstance(exc, EmbeddingAuthError):
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=_envelope("EMBEDDING_AUTH_ERROR", str(exc)),
            )
        if isinstance(exc, EmbeddingDimensionError):
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=_envelope("EMBEDDING_DIMENSION_ERROR", str(exc)),
            )
        if isinstance(exc, EmbeddingRateLimitError):
            headers = {"Retry-After": str(int(exc.retry_after))} if exc.retry_after else {}
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content=_envelope("EMBEDDING_RATE_LIMITED", str(exc)),
                headers=headers,
            )
        if isinstance(exc, (EmbeddingTimeoutError, EmbeddingUnavailableError)):
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content=_envelope("EMBEDDING_UNAVAILABLE", str(exc)),
            )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content=_envelope("EMBEDDING_ERROR", str(exc)),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            {"loc": ".".join(str(part) for part in err["loc"]), "msg": err["msg"]}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=_envelope("VALIDATION_ERROR", "Request validation failed", {"fields": fields}),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        # Log the full trace server-side; never return internals to the client.
        logger.exception("unhandled_exception", error_type=type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_envelope("INTERNAL_ERROR", "An unexpected error occurred"),
        )
