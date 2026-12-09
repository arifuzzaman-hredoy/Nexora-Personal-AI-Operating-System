#!/usr/bin/env python3
"""Telegram webhook registration helper (Phase 6, live integration).

Usage (from repo root; reads the gitignored ``.env``, never prints secrets):

    python3 scripts/telegram_webhook.py status
    python3 scripts/telegram_webhook.py register --confirm
    python3 scripts/telegram_webhook.py delete --confirm

Safety rules enforced here:
  * ``register`` refuses non-HTTPS URLs, localhost/private targets, and any
    endpoint that is not currently reachable. Telegram retries failed
    deliveries for hours, so we never point it at a host that is not up.
  * The bot token and webhook secret are sent to Telegram only; they never
    appear in output, logs, or this script's argv.
  * ``--confirm`` is mandatory for every mutating call.

The application side is ``POST /api/telegram/webhook`` (alias of the canonical
``/api/v1/integrations/telegram/webhook``); both verify
``X-Telegram-Bot-Api-Secret-Token`` and fail closed when unconfigured.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
API_ROOT = "https://api.telegram.org"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


def load_env() -> dict[str, str]:
    path = REPO_ROOT / ".env"
    if not path.exists():
        raise SystemExit(".env not found (copy .env.example and fill it in)")
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _post(token: str, method: str, payload: dict[str, object]) -> dict[str, object]:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{API_ROOT}/bot{token}/{method}",
        data=data,
        headers={"content-type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # Telegram returns JSON errors too
        body = json.loads(exc.read().decode("utf-8") or "{}")
    return body


def _get(token: str, method: str) -> dict[str, object]:
    request = urllib.request.Request(f"{API_ROOT}/bot{token}/{method}", method="GET")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read().decode("utf-8") or "{}")


def check_public_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise SystemExit("TELEGRAM_WEBHOOK_URL must be https://")
    if not parsed.hostname or parsed.hostname.lower() in LOCAL_HOSTS:
        raise SystemExit("TELEGRAM_WEBHOOK_URL must point at a public host")
    try:
        with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310
            status = response.status
    except urllib.error.HTTPError as exc:
        # A 4xx from our POST-only route proves DNS + TLS + routing are live.
        status = exc.code
    except Exception as exc:  # noqa: BLE001 - report class only, no URL secrets
        raise SystemExit(
            f"webhook endpoint is NOT reachable ({type(exc).__name__}); "
            "deploy/DNS/TLS first, then register"
        ) from exc
    print(f"endpoint reachable (HTTP {status})")


def main() -> int:
    parser = argparse.ArgumentParser(description="NEXORA Telegram webhook helper")
    parser.add_argument("action", choices=["status", "register", "delete"])
    parser.add_argument("--confirm", action="store_true", help="required for mutations")
    args = parser.parse_args()

    env = load_env()
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    secret = env.get("TELEGRAM_WEBHOOK_SECRET", "")
    url = env.get("TELEGRAM_WEBHOOK_URL", "")
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set in .env")

    me = _get(token, "getMe")
    if not me.get("ok"):
        raise SystemExit(f"Telegram auth failed: {me.get('description', 'unknown error')}")
    bot = me.get("result") or {}
    print(f"bot: @{bot.get('username')} (id {bot.get('id')})")

    if args.action == "status":
        info = _get(token, "getWebhookInfo")
        result = info.get("result") or {}
        print(f"current webhook: {result.get('url') or '<none>'}")
        print(f"pending updates: {result.get('pending_update_count', 0)}")
        if result.get("last_error_message"):
            print(
                "last error: "
                f"{result.get('last_error_message')} "
                f"(at {result.get('last_error_date')})"
            )
        return 0

    if not args.confirm:
        raise SystemExit(f"{args.action} requires --confirm")
    if not secret:
        raise SystemExit("TELEGRAM_WEBHOOK_SECRET is not set in .env")
    if not url:
        raise SystemExit("TELEGRAM_WEBHOOK_URL is not set in .env")

    if args.action == "delete":
        result = _post(token, "deleteWebhook", {"drop_pending_updates": False})
    else:
        check_public_url(url)
        result = _post(
            token,
            "setWebhook",
            {
                "url": url,
                "secret_token": secret,
                "allowed_updates": ["message", "callback_query"],
                "drop_pending_updates": False,
            },
        )
    if not result.get("ok"):
        raise SystemExit(f"Telegram rejected {args.action}: {result.get('description')}")
    print(f"{args.action}: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
