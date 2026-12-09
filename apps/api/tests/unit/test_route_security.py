"""Structural security tests: every mutating route must be CSRF-protected.

This catches the most common real-world auth bug: a new endpoint added without
the protection dependency. It inspects the FastAPI dependency graph, so it
cannot be satisfied by documentation.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from app.main import app
from fastapi.routing import APIRoute

MUTATING_METHODS = {"POST", "PATCH", "PUT", "DELETE"}

# These routes legitimately have no session yet (they create one), or are liveness.
# telegram_webhook (Phase 6): authenticated by the Telegram secret-token header
# instead of a session (fail-closed 401/503); it must never accept session auth.
# Windows Local Agent routes (Mission 15): authenticated by a paired device
# Bearer token (SHA-256 stored, revocation enforced) instead of a browser
# session; they must never accept session auth. Bearer enforcement is tested in
# tests/integration/test_computer_agent.py.
EXEMPT_ENDPOINTS = {
    "login",
    "bootstrap_owner",
    "telegram_webhook",
    "telegram_webhook_public",
    "heartbeat",
    "poll_task",
    "submit_result",
}
# readiness mirrors health: unauthenticated probes must reach it; it exposes
# only version/status aggregates, no user data.
PUBLIC_ENDPOINTS = {"root", "health", "info", "ping", "setup_status", "readiness"}


def _iter_api_routes(routes) -> Iterator[APIRoute]:
    """Walk the router tree, including FastAPI's lazy _IncludedRouter wrappers.

    Included routers keep their un-prefixed child routes, so assertions are keyed
    on endpoint names rather than paths.
    """
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from _iter_api_routes(route.original_router.routes)


def _dependency_names(dependant) -> Iterator[str]:
    for dependency in dependant.dependencies:
        call = dependency.call
        yield getattr(call, "__name__", str(call))
        yield from _dependency_names(dependency)


def _endpoint_name(route: APIRoute) -> str:
    return getattr(route.endpoint, "__name__", "")


ALL_API_ROUTES = list(_iter_api_routes(app.routes))
MUTATING_ROUTES = [
    route
    for route in ALL_API_ROUTES
    if set(route.methods or set()) & MUTATING_METHODS
    and _endpoint_name(route) not in EXEMPT_ENDPOINTS
]
AUTHENTICATED_ROUTES = [
    route
    for route in ALL_API_ROUTES
    if _endpoint_name(route) not in PUBLIC_ENDPOINTS | EXEMPT_ENDPOINTS
]


def test_route_discovery_finds_the_api() -> None:
    # Guards against the introspection silently returning nothing.
    assert len(ALL_API_ROUTES) >= 15
    assert len(MUTATING_ROUTES) >= 8


@pytest.mark.parametrize(
    "route", MUTATING_ROUTES, ids=lambda route: f"{sorted(route.methods)} {route.path}"
)
def test_mutating_route_requires_csrf(route: APIRoute) -> None:
    names = set(_dependency_names(route.dependant))
    assert "require_csrf" in names, f"{route.path} ({_endpoint_name(route)}) lacks CSRF"


@pytest.mark.parametrize(
    "route",
    AUTHENTICATED_ROUTES,
    ids=lambda route: f"{sorted(route.methods)} {route.path}",
)
def test_protected_routes_require_authentication(route: APIRoute) -> None:
    names = set(_dependency_names(route.dependant))
    assert "get_current_session" in names, f"{route.path} ({_endpoint_name(route)}) is public"


def test_openapi_documents_the_contract() -> None:
    schema = app.openapi()
    assert schema["info"]["title"] == "NEXORA API"
    assert "/api/v1/auth/session" in schema["paths"]
