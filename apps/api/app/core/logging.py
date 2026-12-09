"""Structured logging with mandatory secret redaction.

Every log record is JSON. A redaction processor runs on every event, so a
mistake in a call site cannot leak a token into the logs.
"""

from __future__ import annotations

import logging
import re
import sys
from contextvars import ContextVar
from typing import Any

import structlog

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
user_id_var: ContextVar[str | None] = ContextVar("user_id", default=None)

_SENSITIVE_KEY = re.compile(
    r"(?i)(pass(word)?|secret|token|api[_-]?key|authorization|cookie|master[_-]?key|"
    r"private[_-]?key|session|csrf|totp)"
)
_SENSITIVE_VALUE = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})")
# Inline ``NAME=value`` assignments for secret-bearing names inside arbitrary
# text blobs (e.g. an accidentally printed .env line). The value is masked; the
# variable name is preserved so operators can still see *what* leaked.
_SENSITIVE_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API[_-]?KEY|MASTER[_-]?KEY|"
    r"PRIVATE[_-]?KEY|CLIENT[_-]?SECRET)[A-Z0-9_]*)\s*=\s*([^\s]+)"
)
# Credentials embedded in connection URLs: scheme://user:password@host.
_URL_CREDENTIALS = re.compile(r"(://[^/\s:@]+):([^/\s@]+)@")
REDACTED = "[REDACTED]"


def _redact_text(value: str) -> str:
    """Mask secrets embedded in free-form text (assignments, URL credentials)."""
    masked = _SENSITIVE_ASSIGNMENT.sub(lambda m: f"{m.group(1)}={REDACTED}", value)
    masked = _URL_CREDENTIALS.sub(lambda m: f"{m.group(1)}:{REDACTED}@", masked)
    return masked

_MAX_DEPTH = 6


def redact(value: Any, _depth: int = 0) -> Any:
    """Recursively redact sensitive keys and credential-shaped values."""
    if _depth > _MAX_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        return {
            key: (REDACTED if _SENSITIVE_KEY.search(str(key)) else redact(val, _depth + 1))
            for key, val in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [redact(item, _depth + 1) for item in value]
    if isinstance(value, str):
        masked = _redact_text(value)
        if _SENSITIVE_VALUE.search(masked):
            return REDACTED
        return masked
    return value


def _redaction_processor(_logger: Any, _name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    return redact(event_dict)


def _add_request_context(_logger: Any, _name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    if (rid := request_id_var.get()) is not None:
        event_dict.setdefault("request_id", rid)
    if (uid := user_id_var.get()) is not None:
        event_dict.setdefault("user_id", uid)
    return event_dict


def configure_logging(level: str = "INFO", *, json_output: bool = True) -> None:
    """Configure stdlib logging and structlog once at startup."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=numeric_level,
        force=True,
    )
    # Quiet noisy libraries; never silence our own warnings.
    for noisy in ("uvicorn.access", "sqlalchemy.engine.Engine"):
        logging.getLogger(noisy).setLevel(max(numeric_level, logging.WARNING))

    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _add_request_context,
        _redaction_processor,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    processors.append(
        structlog.processors.JSONRenderer() if json_output else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = "nexora") -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
