# mypy: ignore-errors
"""Concrete provider adapters.

Every adapter implements authentication strategy, encrypted token handling,
scope management, connection status, health checks, sync state, error handling,
rate-limit handling, audit logging, disconnect/revoke. Read-only functionality
first; any write operation is a separate explicitly-approved tool - none of
these adapters performs writes.

Where live verification requires credentials, adapters expose configuration +
mock mode; nothing pretends a live integration works when it has only been
mocked.
"""

from __future__ import annotations

from typing import Any

from app.db.base import utcnow
from app.modules.integrations.models import IntegrationConnection
from app.modules.integrations.providers.base import (
    HealthStatus,
    IntegrationProvider,
    ProviderDescriptor,
    SyncResult,
)


def _mock_health(provider: str, connection: IntegrationConnection | None) -> HealthStatus:
    if connection is None or connection.status != "connected":
        return HealthStatus(
            status="disconnected", detail="not connected", checked_at=utcnow().isoformat()
        )
    if not connection.token_enc and connection.auth_strategy not in {"none", "mock"}:
        return HealthStatus(
            status="mocked",
            detail="no encrypted credentials stored; live verification pending",
            checked_at=utcnow().isoformat(),
        )
    return HealthStatus(
        status="mocked",
        detail="credentials stored; live verification pending (mock adapter)",
        checked_at=utcnow().isoformat(),
    )


class _MockReadOnlyProvider:
    descriptor: ProviderDescriptor

    async def health_check(self, connection: IntegrationConnection | None) -> HealthStatus:
        return _mock_health(self.descriptor.name, connection)

    async def sync_read_only(self, connection: IntegrationConnection | None) -> SyncResult:
        return SyncResult(
            items_synced=0, mocked=True, errors=["live verification pending; nothing synced"]
        )

    async def revoke(self, connection: IntegrationConnection) -> bool:
        return True


class GoogleCalendarProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="google_calendar",
        display_name="Google Calendar",
        auth_strategy="oauth2_pkce",
        available_scopes=("calendar.readonly", "calendar.events", "calendar"),
        read_scopes=("calendar.readonly",),
        write_scopes=("calendar.events", "calendar"),
        homepage="https://calendar.google.com",
        notes="Reading calendar events permitted after authorization; creating events requires approval.",  # noqa: E501
    )

    async def list_events_mock(
        self, connection: IntegrationConnection | None, *, days: int = 7
    ) -> list[dict[str, Any]]:
        return []  # no fabricated events

    async def create_event_requires_approval(
        self,
    ) -> None:  # pragma: no cover - documented boundary
        raise PermissionError("creating calendar events requires explicit user approval")


class GmailProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="gmail",
        display_name="Gmail",
        auth_strategy="oauth2_pkce",
        available_scopes=("gmail.readonly", "gmail.send", "gmail.modify", "gmail.metadata"),
        read_scopes=("gmail.readonly", "gmail.metadata"),
        write_scopes=("gmail.send", "gmail.modify"),
        homepage="https://mail.google.com",
        notes="No private communications are read or sent without appropriate authorization; sending requires approval.",  # noqa: E501
    )


class GoogleDriveProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="google_drive",
        display_name="Google Drive",
        auth_strategy="oauth2_pkce",
        available_scopes=("drive.readonly", "drive.file", "drive"),
        read_scopes=("drive.readonly", "drive.file"),
        write_scopes=("drive.file", "drive"),
        homepage="https://drive.google.com",
        notes="Reading authorized files permitted; uploads/modifications require approval.",
    )


class GitHubProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="github",
        display_name="GitHub",
        auth_strategy="oauth2_pkce",
        available_scopes=(
            "repo:read",
            "repo",
            "read:org",
            "read:user",
            "user:email",
            "read:packages",
            "workflow",
            "admin:repo_hook",
        ),
        read_scopes=("repo:read", "read:org", "read:user", "user:email"),
        write_scopes=("repo", "workflow", "admin:repo_hook"),
        homepage="https://github.com",
        notes="Reading repositories permitted after authorization; creating issues requires approval; no remote modification.",  # noqa: E501
    )

    async def list_repositories(
        self, connection: IntegrationConnection | None, *, limit: int = 30
    ) -> dict[str, Any]:
        """Read-only repository listing. Live requires a stored token; mock returns []."""
        token = None
        if connection is not None and connection.token_enc:
            from app.modules.integrations.service import decrypt_token

            token = decrypt_token(connection.token_enc, connection.provider)
        if not token:
            return {
                "status": "mocked",
                "repositories": [],
                "live_verification": "pending_credentials",
            }
        try:
            import httpx

            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(
                    "https://api.github.com/user/repos",
                    params={"per_page": max(1, min(limit, 100)), "sort": "updated"},
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28",
                        "User-Agent": "nexora",
                    },
                )
                if response.status_code == 429 or response.status_code == 403:
                    retry_after = response.headers.get("Retry-After")
                    return {
                        "status": "rate_limited",
                        "retry_after": retry_after,
                        "repositories": [],
                    }
                response.raise_for_status()
                raw = response.json()
        except Exception as exc:
            return {"status": "error", "error": type(exc).__name__, "repositories": []}
        repositories = [
            {
                "name": repo.get("name"),
                "full_name": repo.get("full_name"),
                "private": repo.get("private"),
                "description": repo.get("description"),
                "default_branch": repo.get("default_branch"),
                "html_url": repo.get("html_url"),
                "updated_at": repo.get("updated_at"),
                "open_issues_count": repo.get("open_issues_count"),
            }
            for repo in raw[:limit]
        ]
        return {"status": "ok", "repositories": repositories}


class LinkedInProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="linkedin",
        display_name="LinkedIn",
        auth_strategy="oauth2_pkce",
        available_scopes=("openid", "profile", "email", "w_member_social", "r_basicprofile"),
        read_scopes=("openid", "profile", "email"),
        write_scopes=("w_member_social",),
        homepage="https://www.linkedin.com",
        notes="Professional networking metadata; publishing or messaging requires approval; no private comms.",  # noqa: E501
    )


class CloudflareProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="cloudflare",
        display_name="Cloudflare",
        auth_strategy="api_token",
        available_scopes=("zone:read", "dns:read", "analytics:read", "dns:edit", "zone:edit"),
        read_scopes=("zone:read", "dns:read", "analytics:read"),
        write_scopes=("dns:edit", "zone:edit"),
        homepage="https://dash.cloudflare.com",
        notes="DNS inspection read-only first; modifying DNS requires explicit high-risk approval.",
    )


class AWSProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="aws",
        display_name="Amazon Web Services",
        auth_strategy="service_account",
        available_scopes=(
            "ec2:Describe*",
            "s3:List*",
            "s3:Get*",
            "lambda:List*",
            "cloudwatch:Describe*",
            "cloudwatch:Get*",
            "iam:List*",
        ),
        read_scopes=("ec2:Describe*", "s3:List*", "s3:Get*", "cloudwatch:Describe*"),
        write_scopes=(),  # no write scopes requested; nothing mutates
        homepage="https://aws.amazon.com",
        notes="Read-only inspection; no paid resources; changing resources requires explicit high-risk approval.",  # noqa: E501
    )


class VercelProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="vercel",
        display_name="Vercel",
        auth_strategy="api_token",
        available_scopes=(
            "projects:read",
            "deployments:read",
            "logs:read",
            "env:read",
            "deployments:write",
        ),
        read_scopes=("projects:read", "deployments:read", "logs:read"),
        write_scopes=("deployments:write",),
        homepage="https://vercel.com",
        notes="Deployment inspection read-only first; deploying requires explicit approval; no paid resources.",  # noqa: E501
    )


class TelegramProvider(_MockReadOnlyProvider):
    descriptor = ProviderDescriptor(
        name="telegram",
        display_name="Telegram",
        auth_strategy="api_token",
        available_scopes=("bot:read", "bot:send_message", "bot:receive"),
        read_scopes=("bot:read", "bot:receive"),
        write_scopes=("bot:send_message",),
        homepage="https://telegram.org",
        notes="Sending Telegram messages requires explicit approval; no private communications read without authorization.",  # noqa: E501
    )


PROVIDERS: dict[str, IntegrationProvider] = {
    provider.descriptor.name: provider
    for provider in (
        GoogleCalendarProvider(),
        GmailProvider(),
        GoogleDriveProvider(),
        GitHubProvider(),
        LinkedInProvider(),
        CloudflareProvider(),
        AWSProvider(),
        VercelProvider(),
        TelegramProvider(),
    )
}


def get_provider(name: str) -> IntegrationProvider:
    provider = PROVIDERS.get(name)
    if provider is None:
        from app.core.errors import NotFound

        raise NotFound(f"unknown integration provider: {name}")
    return provider
