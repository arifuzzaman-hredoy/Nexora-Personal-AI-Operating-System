"""Deterministic provider used by tests and by offline development.

It is intentionally not a mock object: it satisfies the same protocol as the
HTTP adapters, returns realistic usage numbers, and streams in chunks. That
lets the full orchestrator, tool and approval pipeline run with no network and
no API key.

Planning behaviour is rule-based and therefore reproducible:

* ``[[tool:settings.get {"x": 1}]]`` in the user message forces a plan step.
* Mentions of "health" / "preferences" / "theme" / "rename" map to the small
  Phase 3 tool catalogue.
* Anything else is a plain chat turn with no tool calls.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

from app.ai.providers.base import (
    ChatMessage,
    CompletionRequest,
    CompletionResult,
    Provider,
    StreamChunk,
    Usage,
)

_TOOL_DIRECTIVE = re.compile(r"\[\[tool:([a-zA-Z0-9_.]+)(?:\s+(\{.*?\}))?\]\]", re.DOTALL)
_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


def _last_user(messages: tuple[ChatMessage, ...]) -> str:
    for message in reversed(messages):
        if message.role == "user":
            return message.content
    return ""


class FakeProvider(Provider):
    name = "fake"
    model = "nexora-fake-1"

    async def complete(self, request: CompletionRequest) -> CompletionResult:
        if request.json_mode:
            text = self._plan(request)
        else:
            text = self._answer(request)
        return CompletionResult(
            text=text,
            usage=Usage(
                prompt_tokens=request.token_estimate(),
                completion_tokens=_estimate_tokens(text),
            ),
            finish_reason="stop",
            model=request.model,
        )

    async def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]:
        text = self._plan(request) if request.json_mode else self._answer(request)
        # Small chunks make the streamed UI behave like a real model.
        for start in range(0, len(text), 48):
            yield StreamChunk(text=text[start : start + 48])
        yield StreamChunk(
            usage=Usage(
                prompt_tokens=request.token_estimate(),
                completion_tokens=_estimate_tokens(text),
            ),
            done=True,
        )

    # ---- planning --------------------------------------------------------
    def _plan(self, request: CompletionRequest) -> str:
        user = _last_user(request.messages)
        steps: list[dict[str, Any]] = []
        packs: list[str] = []

        for index, match in enumerate(_TOOL_DIRECTIVE.finditer(user)):
            name = match.group(1)
            raw_args = match.group(2)
            args: dict[str, Any] = {}
            if raw_args:
                try:
                    parsed = json.loads(raw_args)
                    if isinstance(parsed, dict):
                        args = parsed
                except json.JSONDecodeError:
                    args = {}
            steps.append(
                {
                    "id": f"s{index + 1}",
                    "tool": name,
                    "args": args,
                    "depends_on": [],
                    "rationale": "Explicit tool directive",
                }
            )
            packs.append(name.split(".", 1)[0])

        lowered = user.lower()
        if not steps:
            if "health" in lowered:
                steps.append(
                    {
                        "id": "s1",
                        "tool": "system.health",
                        "args": {},
                        "depends_on": [],
                        "rationale": "User asked about system health",
                    }
                )
                packs.append("system")
            elif "preference" in lowered or "settings" in lowered:
                steps.append(
                    {
                        "id": "s1",
                        "tool": "settings.get",
                        "args": {},
                        "depends_on": [],
                        "rationale": "User asked about preferences",
                    }
                )
                packs.append("settings")
            elif "theme" in lowered and any(
                word in lowered for word in ("dark", "light", "system")
            ):
                theme = next(word for word in ("dark", "light", "system") if word in lowered)
                steps.append(
                    {
                        "id": "s1",
                        "tool": "settings.update_preferences",
                        "args": {"theme": theme},
                        "depends_on": [],
                        "rationale": "User asked to change the theme",
                    }
                )
                packs.append("settings")
            elif "rename" in lowered:
                title_match = re.search(r'to\s+"([^"]{1,200})"', user)
                title = title_match.group(1) if title_match else "Renamed conversation"
                steps.append(
                    {
                        "id": "s1",
                        "tool": "conversation.rename",
                        "args": {"title": title},
                        "depends_on": [],
                        "rationale": "User asked to rename the conversation",
                    }
                )
                packs.append("system")

        intent = steps[0]["tool"].replace(".", "_") if steps else "chat"
        return json.dumps(
            {
                "intent": intent,
                "packs": sorted(set(packs)),
                "steps": steps,
                "assumptions": [],
                "confidence": 0.9,
                "response": "",
            },
            separators=(",", ":"),
        )

    # ---- synthesis -------------------------------------------------------
    def _answer(self, request: CompletionRequest) -> str:
        user = _last_user(request.messages)
        results: list[str] = []
        for message in request.messages:
            if message.role != "tool":
                continue
            try:
                payload = json.loads(message.content)
            except json.JSONDecodeError:
                payload = message.content
            results.append(f"- **{message.name or 'tool'}** → `{json.dumps(payload)[:400]}`")
        if results:
            return "Here is what I found:\n\n" + "\n".join(results)
        subject = _JSON_BLOCK.sub("", user).strip() or "your request"
        return (
            f"Understood — you said: “{subject[:300]}”.\n\n"
            "No live model is configured, so this reply came from NEXORA's deterministic "
            "offline provider. Configure a provider in Settings → AI to use a hosted model."
        )
