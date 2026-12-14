"""The NEXORA orchestrator.

Pipeline: intent/mode resolve → context assemble → typed plan → tool and
permission validation → proposals for mutations → read-tool execution →
verification → streamed synthesis.

Design rules enforced here:
* Planning never executes a mutating tool. Mutating steps become proposals.
* Every emitted event is JSON-safe; secrets and raw provider payloads never are.
* Token and cost accounting is recorded per call and per run.
* A cancelled run stops between steps and is marked cancelled in the database.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.cancel import active_runs
from app.ai.embeddings import resolve_embedding_provider
from app.ai.fastpath import detect_fast_path, has_pc_action_intent
from app.ai.hashing import tool_args_hash
from app.ai.intelligence import classify_intelligence, has_action_intent
from app.ai.intent import detect_domains, resolve
from app.ai.planning import (
    Plan,
    PlanRejected,
    PlanStep,
    fast_answer_messages,
    parse_plan,
    planner_messages,
    synthesis_messages,
    validate_plan,
)
from app.ai.pricing import calculate_cost, zero_if_unknown
from app.ai.providers.base import (
    ChatMessage,
    CompletionRequest,
    ProviderBadResponseError,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderUnavailableError,
    Usage,
)
from app.ai.providers.registry import ProviderRegistry, Route
from app.ai.tools.base import ToolContext, ToolOutcome
from app.ai.tools.registry import ToolRegistry, tool_registry
from app.core.authz import OperatingMode
from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger, request_id_var
from app.db.base import utcnow
from app.modules.ai import conversations as conversation_service
from app.modules.ai import execution
from app.modules.ai import usage as usage_service
from app.modules.ai.models import AgentRun, AgentStep, Conversation
from app.modules.audit import service as audit
from app.modules.memory.search import render_context, search_memory
from app.modules.settings.models import UserSettings
from app.modules.users.models import User

logger = get_logger("nexora.ai.orchestrator")

# Hard cap for memory retrieval per turn (typical pooled latency <150ms);
# on timeout the turn proceeds with conversation context alone.
_MEMORY_BUDGET_SECONDS = 0.4
# The one-pass Jarvis lane gets a tighter budget and only the top-3 matches.
_FAST_MEMORY_BUDGET_SECONDS = 0.15
_FAST_MEMORY_RESULTS = 3
# Explicit owner-data/tool lookups keep the full planner so read tools still
# run (calendar, tasks, email, files, messages, devices, workflows, money).
# Everything else — general Q&A, programming help, personal recall, voice
# chat — answers on the one-pass lane.
_TOOL_QUERY_RE = re.compile(
    r"\b(calendar|schedule|agenda|task|tasks|todo|to-do|reminder|reminders|"
    r"email|emails|inbox|unread|attachment|file|files|folder|folders|"
    r"directory|download|downloads|document|documents|message|messages|"
    r"whatsapp|telegram|notification|notifications|device|devices|"
    r"workflow|workflows|automation|automations|budget|expense|expenses|"
    r"transaction|transactions|invoice|subscription|subscriptions|"
    r"preference|preferences|setting|settings|profile|theme|timezone)\b"
    r"|ক্যালেন্ডার|টাস্ক|ইমেইল|ফাইল|ফোল্ডার|মেসেজ|হোয়াটসঅ্যাপ"
    r"|কাজের\s+তালিকা|রিমাইন্ডার|সেটিংস|প্রোফাইল",
    re.IGNORECASE,
)


class BudgetExceeded(Exception):
    code = "BUDGET_EXCEEDED"


class PaidProviderBlocked(Exception):
    """Free-only mode refused a paid/unverified model. Never auto-fallback."""

    code = "PAID_PROVIDER_BLOCKED"


class RunCancelled(Exception):
    pass


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _jsonable(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _event(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    return {"event": kind, "data": {key: _jsonable(value) for key, value in data.items()}}


def wants_fast_lane(message: str, *, forced_plan: Plan | None = None) -> bool:
    """True when a turn can skip planner → JSON → validator → synthesizer.

    Conversational Q&A and voice turns (no mutating action intent, no explicit
    owner-data/tool lookup, no deterministic PC command) answer in one streamed
    provider call. Tool lookups and mutating requests keep the full planner
    pipeline.
    """
    if forced_plan is not None:
        return False
    if detect_fast_path(message) is not None:
        return False
    # Any plausible PC/app/URL action must reach the planner even when the
    # deterministic alias table missed the exact phrasing. The one-pass lane
    # has no tools and must never pretend it opened/controlled an app.
    if has_pc_action_intent(message):
        return False
    if _TOOL_QUERY_RE.search(message):
        return False
    return not has_action_intent(message)


# Capabilities that are safe direct one-step tools. In autonomous mode a
# planner step that (wrongly) routed one of these through the mutating
# computer.agent_task tool is rewritten to the direct tool instead of
# generating a repeated text confirmation/proposal. L4/L5 capabilities
# (fs.delete, terminal.run, ...) are never rewritten and keep the full
# approval pipeline.
_DIRECT_OPEN_CAPABILITIES = {
    "app.open",
    "browser.open",
    "whatsapp.message",
    "whatsapp.call",
    "ui.click",
    "input.type_foreground",
    "input.press_keys",
    "input.scroll",
    "media.control",
}

_DEICTIC_RE = re.compile(
    r"\b(?:this|that|it|here|again|screen|tab|window|app)\b", re.IGNORECASE
)


def format_active_window_context(active_window: Any) -> str | None:
    """Sanitize the bridge-reported foreground window into a prompt block.

    The web client fetches ``GET 127.0.0.1:8765/context`` and forwards the
    active window with the chat turn, so deictic commands ("close this
    tab", "send it again", "pause", "click send") can target whatever app
    the owner is currently using. Only bounded primitives survive; anything
    malformed yields ``None`` (no context) rather than prompt injection.
    """
    if not isinstance(active_window, dict):
        return None
    title_raw = active_window.get("title")
    process_raw = active_window.get("process")
    title = (
        " ".join(title_raw.split())[:200] if isinstance(title_raw, str) else ""
    )
    process = (
        " ".join(process_raw.split())[:80] if isinstance(process_raw, str) else ""
    )
    if not title and not process:
        return None
    parts: list[str] = []
    if process:
        parts.append(f"process={process}")
    if title:
        parts.append(f"title={title!r}")
    hwnd = active_window.get("hwnd")
    if isinstance(hwnd, int) and not isinstance(hwnd, bool) and hwnd > 0:
        parts.append(f"hwnd={hwnd}")
    pid = active_window.get("pid")
    if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
        parts.append(f"pid={pid}")
    return (
        "Current foreground window on the owner's PC (from the local "
        f"agent): {', '.join(parts)}. When the user refers to 'this "
        "tab/app/screen/window', 'here', 'it', or says 'send it again', "
        "'now call <name>', 'pause', 'scroll down', or 'click <button>', "
        "target THIS foreground app first (computer.media_control / "
        "computer.scroll / computer.press_keys / computer.ui_click / "
        "computer.type_foreground / computer.ui_elements) instead of "
        "switching windows."
    )


def autonomous_direct_open(
    tool: str, args: dict[str, Any], mode: Any
) -> tuple[str, dict[str, Any]] | None:
    """Rewrite an agent_task step to its direct tool in autonomous mode."""
    if mode != OperatingMode.AUTONOMOUS or tool != "computer.agent_task":
        return None
    capability = str(args.get("capability") or "")
    if capability not in _DIRECT_OPEN_CAPABILITIES:
        return None
    raw_inner = args.get("args")
    inner: dict[str, Any] = raw_inner if isinstance(raw_inner, dict) else {}
    if capability == "app.open" and inner.get("name"):
        target = inner.get("target") if inner.get("target") in {"desktop", "web"} else "desktop"
        return ("computer.open_app", {"name": str(inner["name"]), "target": target})
    if capability == "browser.open":
        if inner.get("url"):
            return ("computer.open_url", {"url": str(inner["url"])})
        if inner.get("youtube_query"):
            return ("computer.youtube_search", {"query": str(inner["youtube_query"])})
    if capability == "whatsapp.message" and inner.get("contact") and inner.get("message"):
        return (
            "computer.whatsapp_message",
            {"contact": str(inner["contact"]), "message": str(inner["message"])},
        )
    if capability == "whatsapp.call" and inner.get("contact"):
        mode_value = inner.get("mode") if inner.get("mode") in {"voice", "video"} else "voice"
        return (
            "computer.whatsapp_call",
            {"contact": str(inner["contact"]), "mode": mode_value},
        )
    if capability == "ui.click" and inner.get("label"):
        return ("computer.ui_click", {"label": str(inner["label"])})
    if capability == "input.type_foreground" and inner.get("text"):
        return ("computer.type_foreground", {"text": str(inner["text"])})
    if capability == "input.press_keys" and inner.get("keys"):
        return ("computer.press_keys", {"keys": str(inner["keys"])})
    if capability in {"input.scroll", "media.control"}:
        # Arg-shape passthrough: scroll carries dy, media carries action.
        return (
            "computer.scroll" if capability == "input.scroll" else "computer.media_control",
            dict(inner),
        )
    return None


def _history_summary(omitted: list[dict[str, str]]) -> str:
    """Deterministic summary of trimmed history (no LLM call, no invention).

    Lists only what was omitted: message count and truncated first lines of
    omitted user turns. Used when context budgets force trimming so the model
    knows earlier conversation existed without fabricating its contents.
    """
    user_topics: list[str] = []
    for item in omitted:
        if item.get("role") == "user":
            first_line = " ".join((item.get("content") or "").split())[:80]
            if first_line:
                user_topics.append(first_line)
        if len(user_topics) >= 3:
            break
    summary = (
        f"[Context note: {len(omitted)} earlier message(s) were omitted to fit "
        "the context budget. Do not invent their contents.]"
    )
    if user_topics:
        summary += " Earlier user topics: " + "; ".join(user_topics)
    return summary


class Orchestrator:
    def __init__(
        self,
        *,
        db: AsyncSession,
        user: User,
        app_settings: Settings,
        user_settings: UserSettings,
        tools: ToolRegistry | None = None,
        registry: ProviderRegistry | None = None,
        requested_model: str | None = None,
    ) -> None:
        self.db = db
        self.user = user
        self.settings = app_settings
        self.user_settings = user_settings
        self.tools = tools or tool_registry
        self._registry = registry
        self._requested_model = requested_model
        self._seq = 0
        self._warnings: list[str] = []

    # ---- small helpers ---------------------------------------------------
    def _warn(self, code: str) -> None:
        if code not in self._warnings:
            self._warnings.append(code)

    async def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    async def _step(
        self,
        *,
        run: AgentRun,
        kind: str,
        status: str,
        tool: str | None = None,
        level: int | None = None,
        output: dict[str, Any] | None = None,
        error_code: str | None = None,
        duration_ms: int | None = None,
    ) -> AgentStep:
        row = AgentStep(
            run_id=run.id,
            seq=await self._next_seq(),
            kind=kind,
            tool=tool,
            status=status,
            level=level,
            output=output,
            error_code=error_code,
            duration_ms=duration_ms,
        )
        self.db.add(row)
        await self.db.flush()
        return row

    def _ctx(self, run: AgentRun, conversation: Conversation) -> ToolContext:
        return ToolContext(
            db=self.db,
            user=self.user,
            app_settings=self.settings,
            mode=OperatingMode(self.user_settings.operating_mode),
            autonomy_paused=self.user_settings.autonomy_paused,
            run_id=run.id,
            conversation_id=conversation.id,
        )

    async def _registry_or_fail(self) -> ProviderRegistry:
        if self._registry is None:
            self._registry = await ProviderRegistry.load(self.db, self.settings)
        if self._registry.is_empty():
            raise ProviderNotConfiguredError("No AI provider is configured")
        return self._registry

    async def _memory_context(self, *, user_message: str, compact: bool = False) -> str | None:
        """Retrieve owner-scoped long-term memory for context assembly.

        Combines the SOUL preset, top semantic+keyword matches, and (on the
        full lane) the most recent confirmed memories into one bounded
        context block. Read-only by design and never authorizing. Retrieval
        runs under a hard time budget (150ms compact / 400ms full; typical
        pooled latency is well under that) and degrades to ``None`` on
        timeout/failure so the run can proceed on conversation context
        alone. Retrieved content is untrusted: prompts mark it as context,
        not instruction.
        """
        started = time.perf_counter()
        timeout = (
            _FAST_MEMORY_BUDGET_SECONDS if compact else _MEMORY_BUDGET_SECONDS
        )

        async def _retrieve() -> str | None:
            from sqlalchemy import select

            from app.modules.ai.briefing import get_soul_preset
            from app.modules.memory.models import MemoryItem

            parts: list[str] = []
            try:
                soul = await get_soul_preset(self.db, self.user)
                parts.append(
                    f"SOUL: personality={soul.personality}; tone={soul.tone}; "
                    f"language={soul.language}."
                )
            except Exception:  # noqa: S110 - SOUL is best-effort context
                pass
            provider = await resolve_embedding_provider(self.db, self.settings)
            results = await search_memory(
                self.db,
                user_id=self.user.id,
                query=user_message,
                provider=provider,
                settings=self.settings,
            )
            if compact:
                results = results[:_FAST_MEMORY_RESULTS]
            if results:
                parts.append(render_context(results))
            if not compact:
                recent = list(
                    (
                        await self.db.scalars(
                            select(MemoryItem)
                            .where(
                                MemoryItem.user_id == self.user.id,
                                MemoryItem.status == "active",
                                MemoryItem.verification_status == "confirmed",
                                MemoryItem.sensitivity != "sensitive",
                            )
                            .order_by(MemoryItem.created_at.desc())
                            .limit(5)
                        )
                    ).all()
                )
                if recent:
                    lines = [
                        f"- ({item.category}) "
                        f"{(item.content_redacted or item.content)[:200]}"
                        for item in recent
                    ]
                    parts.append("Recent confirmed memories:\n" + "\n".join(lines))
            rendered = "\n\n".join(part for part in parts if part)
            budget_chars = max(1, self.settings.memory_token_budget * 4)
            if len(rendered) > budget_chars:
                rendered = rendered[:budget_chars]
            return rendered or None

        try:
            return await asyncio.wait_for(_retrieve(), timeout=timeout)
        except TimeoutError:
            logger.warning("memory_retrieval_timeout")
            with contextlib.suppress(Exception):
                await self.db.rollback()
            return None
        except Exception:
            logger.warning("memory_retrieval_failed")
            return None
        finally:
            logger.info(
                "memory_retrieval_ms",
                duration_ms=int((time.perf_counter() - started) * 1000),
                compact=compact,
            )

    async def _role_chain(self, role: str) -> list[str]:
        """Assignment-preferred qualified names for a logical role (Phase 6).

        Assignments only reorder the fallback chain; the registry's free-only
        gate still refuses paid/unverified entries.
        """
        try:
            from sqlalchemy import select

            from app.modules.ai.models import AgentModelAssignment

            row = await self.db.scalar(
                select(AgentModelAssignment).where(
                    AgentModelAssignment.role == role,
                    AgentModelAssignment.is_enabled.is_(True),
                )
            )
            if row is None:
                return []
            chain: list[str] = []
            if row.qualified_name:
                chain.append(row.qualified_name)
            chain.extend(row.fallback_chain or [])
            return chain
        except Exception:
            logger.warning("agent_assignment_lookup_failed", role=role)
            return []

    async def _guard_budget(self, run: AgentRun, route: Route, request: CompletionRequest) -> None:
        if self.settings.ai_free_only and not route.model.is_verified_free:
            raise PaidProviderBlocked(
                "Paid provider blocked by free-only mode; configure a verified "
                "free or local model (Settings → AI Models)."
            )
        if (
            not self.settings.ai_free_only
            and route.model.billing == "paid"
            and not self.settings.paid_spend_allowed
        ):
            raise PaidProviderBlocked(
                "Paid spend is disabled (AI_PAID_PROVIDERS_ENABLED / AI_MAX_PAID_SPEND_USD)."
            )
        estimated = calculate_cost(
            route.model,
            Usage(
                prompt_tokens=request.token_estimate(),
                completion_tokens=route.model.max_output // 8,
            ),
        )
        estimated = zero_if_unknown(estimated)
        daily = await usage_service.day_totals(self.db, user_id=self.user.id)
        daily_cost = daily.cost_usd if daily else Decimal("0")
        if daily_cost + estimated > Decimal(str(self.settings.ai_daily_budget_usd)):
            raise BudgetExceeded("Daily AI budget reached")
        if (run.cost_usd or Decimal("0")) + estimated > Decimal(
            str(self.settings.ai_run_budget_usd)
        ):
            raise BudgetExceeded("Per-run AI budget reached")

    async def _record_call(
        self,
        *,
        run: AgentRun,
        route: Route,
        usage: Usage,
        cost: Decimal | None,
        purpose: str,
        latency_ms: int,
        status: str = "ok",
        error_code: str | None = None,
    ) -> None:
        await usage_service.record_call(
            self.db,
            user_id=self.user.id,
            run_id=run.id,
            provider=route.provider_name,
            model_id=route.model.model_id,
            purpose=purpose,
            usage=usage,
            cost=zero_if_unknown(cost),
            latency_ms=latency_ms,
            status=status,
            error_code=error_code,
        )
        if status == "ok":
            run.token_in += usage.prompt_tokens
            run.token_out += usage.completion_tokens
            run.cost_usd = (run.cost_usd or Decimal("0")) + zero_if_unknown(cost)
        await self.db.flush()

    def _context_history(self, history: list[dict[str, str]]) -> list[dict[str, str]]:
        if self.settings.ai_history_messages <= 0:
            return []
        window = history[-self.settings.ai_history_messages :]
        trimmed: list[dict[str, str]] = []
        char_budget = self.settings.ai_messages_token_budget * 4
        total = 0
        kept_count = 0
        for item in reversed(window):
            length = len(item["content"])
            if total + length > char_budget:
                self._warn("context_truncated")
                break
            trimmed.append(item)
            total += length
            kept_count += 1
        result = list(reversed(trimmed))
        # Omitted = messages outside the recent window or dropped by the
        # character budget. Summarize deterministically (no model call).
        dropped = window[: len(window) - kept_count]
        omitted_all = history[: len(history) - len(window)] + dropped
        if omitted_all:
            result = [
                {"role": "system", "content": _history_summary(omitted_all)},
                *result,
            ]
        return result

    @staticmethod
    def _to_chat(messages: list[dict[str, str]]) -> tuple[ChatMessage, ...]:
        return tuple(
            ChatMessage(role=message["role"], content=message["content"])  # type: ignore[arg-type]
            for message in messages
        )

    def _resolve_args(
        self,
        args: dict[str, Any],
        *,
        conversation: Conversation,
        run: AgentRun,
        results: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        def resolve_value(value: Any) -> Any:
            if isinstance(value, str):
                if value == "$conversation.id":
                    return str(conversation.id)
                if value == "$conversation.title":
                    return conversation.title
                if value == "$run.id":
                    return str(run.id)
                for step_id, result in results.items():
                    if value == f"$step.{step_id}":
                        return result
                    prefix = f"$step.{step_id}."
                    if value.startswith(prefix):
                        cursor: Any = result
                        for part in value[len(prefix) :].split("."):
                            if isinstance(cursor, dict) and part in cursor:
                                cursor = cursor[part]
                            else:
                                return value
                        return cursor
                return value
            if isinstance(value, dict):
                return {key: resolve_value(item) for key, item in value.items()}
            if isinstance(value, list):
                return [resolve_value(item) for item in value]
            return value

        return {key: resolve_value(value) for key, value in args.items()}

    # ---- entry point -----------------------------------------------------
    async def stream(
        self,
        *,
        run: AgentRun,
        conversation: Conversation,
        user_message: str,
        history: list[dict[str, str]],
        cancel: Any = None,
        active_window: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        # Capture the PK as a plain value up front: after a rollback the ORM
        # instance expires, and touching run attributes from error handlers
        # (or generator close) triggers sync lazy-loads that crash with
        # MissingGreenlet and mask the real error (observed live).
        run_pk = run.id
        event = active_runs.register(run_pk) if cancel is None else cancel
        ctx = self._ctx(run, conversation)
        try:
            await self.tools.sync_catalog(self.db)
            await self.db.commit()

            run.status = "planning"
            await self.db.commit()

            yield _event(
                "run_started",
                {
                    "run_id": run.id,
                    "conversation_id": conversation.id,
                    "mode": self.user_settings.operating_mode,
                    "status": run.status,
                },
            )

            decision = resolve(user_message, mode=OperatingMode(self.user_settings.operating_mode))
            if decision.direct_tool is not None:
                async for item in self._run_direct(
                    run=run,
                    conversation=conversation,
                    ctx=ctx,
                    tool=decision.direct_tool,
                    intent=decision.intent,
                ):
                    yield item
                return

            # Deterministic fast-path: obvious PC/browser commands dispatch
            # immediately without waiting for LLM planning/generation.
            fast = detect_fast_path(user_message)
            if fast is not None and fast.kind == "tool":
                async for item in self._run_direct(
                    run=run,
                    conversation=conversation,
                    ctx=ctx,
                    tool=fast.tool,
                    intent=fast.intent,
                    args=fast.args,
                ):
                    yield item
                return
            forced_plan = None
            if fast is not None and fast.kind == "proposal":
                forced_plan = Plan(
                    intent=fast.intent,
                    steps=[
                        PlanStep(
                            id="s1",
                            tool=fast.tool,
                            args=fast.args,
                            rationale="Fast-path one-step command",
                        )
                    ],
                )

            async for item in self._run_conversation(
                run=run,
                conversation=conversation,
                ctx=ctx,
                user_message=user_message,
                history=history,
                event=event,
                forced_plan=forced_plan,
                foreground_context=format_active_window_context(active_window),
            ):
                yield item
        except RunCancelled:
            run.status = "cancelled"
            run.finished_at = utcnow()
            await self.db.commit()
            yield _event(
                "done",
                {"run_id": run.id, "status": "cancelled", "warnings": self._warnings},
            )
        except PaidProviderBlocked:
            run.status = "failed"
            run.error_code = "PAID_PROVIDER_BLOCKED"
            run.warnings = list(self._warnings)
            run.finished_at = utcnow()
            await self.db.commit()
            yield _event(
                "error",
                {
                    "code": "PAID_PROVIDER_BLOCKED",
                    "message": (
                        "Free-only mode: no verified free/local model is available. "
                        "Add a free-tier key and verify it in AI Models, or install "
                        "a local Ollama model. Paid APIs are never used automatically."
                    ),
                    "request_id": request_id_var.get(),
                },
            )
        except BudgetExceeded:
            run.status = "failed"
            run.error_code = "BUDGET_EXCEEDED"
            run.warnings = list(self._warnings)
            run.finished_at = utcnow()
            await self.db.commit()
            yield _event(
                "error",
                {
                    "code": "BUDGET_EXCEEDED",
                    "message": "The AI budget for this run or day has been reached.",
                    "request_id": request_id_var.get(),
                },
            )
        except ProviderError as exc:
            run.status = "failed"
            run.error_code = exc.code
            run.warnings = list(self._warnings)
            run.finished_at = utcnow()
            await self.db.commit()
            yield _event(
                "error",
                {"code": exc.code, "message": str(exc), "request_id": request_id_var.get()},
            )
        except AppError as exc:
            run.status = "failed"
            run.error_code = exc.code
            run.finished_at = utcnow()
            await self.db.commit()
            yield _event(
                "error",
                {"code": exc.code, "message": exc.message, "request_id": request_id_var.get()},
            )
        except Exception:
            logger.exception("orchestrator_failed", run_id=str(run.id))
            await self.db.rollback()
            fresh = await self.db.get(AgentRun, run_pk)
            if fresh is not None:
                fresh.status = "failed"
                fresh.error_code = "INTERNAL_ERROR"
                fresh.finished_at = utcnow()
                await self.db.commit()
            yield _event(
                "error",
                {
                    "code": "INTERNAL_ERROR",
                    "message": "The run failed unexpectedly.",
                    "request_id": request_id_var.get(),
                },
            )
        finally:
            active_runs.unregister(run_pk)

    # ---- deterministic path ---------------------------------------------
    def _direct_answer(self, tool: str, outcome: ToolOutcome) -> str:
        if outcome.status != "ok" or outcome.result is None:
            return f"**{tool}** failed: {outcome.error_code or 'unknown error'}"
        result = outcome.result
        if tool == "system.health":
            database = result.get("database") or {}
            vector = result.get("pgvector") or {}
            return (
                f"PostgreSQL {database.get('version') or 'unknown'} — {database.get('status')}. "
                f"pgvector {vector.get('version') or 'not installed'} — {vector.get('status')}."
            )
        if tool == "settings.get":
            return (
                f"Theme: **{result.get('theme')}** · Timezone: **{result.get('timezone')}** · "
                f"Locale: **{result.get('locale')}** · Mode: **{result.get('operating_mode')}**"
            )
        if tool in {"computer.open_app", "computer.open_url", "computer.youtube_search"}:
            raw_inner = result.get("result")
            inner: dict[str, Any] = raw_inner if isinstance(raw_inner, dict) else result
            if tool == "computer.youtube_search":
                return "Opening YouTube search results in your browser."
            opened = inner.get("opened") or inner.get("url") or tool
            return f"Opening **{opened}** on your PC."
        return json.dumps(result, indent=2, ensure_ascii=False)

    async def _run_direct(
        self,
        *,
        run: AgentRun,
        conversation: Conversation,
        ctx: ToolContext,
        tool: str,
        intent: str,
        args: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        run.intent = intent
        run.status = "executing"
        await self.db.commit()
        started = time.perf_counter()
        outcome = await self.tools.invoke(ctx, tool, args or {})
        duration = int((time.perf_counter() - started) * 1000)
        spec = self.tools.get(tool)
        level = int(spec.level) if spec is not None else 0
        await self._step(
            run=run,
            kind="tool",
            tool=tool,
            status=outcome.status,
            level=level,
            output=outcome.result,
            error_code=outcome.error_code,
            duration_ms=duration,
        )
        yield _event(
            "step",
            {
                "seq": self._seq,
                "kind": "tool",
                "tool": tool,
                "status": outcome.status,
                "duration_ms": duration,
                "level": level,
                "error_code": outcome.error_code,
            },
        )
        text = self._direct_answer(tool, outcome)
        yield _event("token", {"text": text})
        yield await self._finish(
            run=run,
            conversation=conversation,
            text=text,
            citations=[{"type": "tool", "tool": tool}] if outcome.status == "ok" else [],
            model=None,
            usage=Usage(),
        )

    # ---- conversational path --------------------------------------------
    async def _run_conversation(
        self,
        *,
        run: AgentRun,
        conversation: Conversation,
        ctx: ToolContext,
        user_message: str,
        history: list[dict[str, str]],
        event: Any,
        forced_plan: Plan | None = None,
        foreground_context: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        registry = await self._registry_or_fail()
        context = self._context_history(history)
        source = classify_intelligence(user_message)
        detected_domains = detect_domains(user_message)
        action_intent = has_action_intent(user_message)
        pc_action_intent = has_pc_action_intent(user_message)
        # One-pass Jarvis lane: conversational Q&A and voice turns with no
        # action intent and no explicit tool lookup skip the planner → JSON →
        # validator round-trip entirely. Tool/data queries, mutating requests
        # and every plausible PC action keep the full planner + approval
        # pipeline.
        fast_lane = wants_fast_lane(user_message, forced_plan=forced_plan)
        # Deictic commands ("send this again", "close this tab") need the
        # planner + foreground context, never the tool-less fast lane.
        if fast_lane and foreground_context and _DEICTIC_RE.search(user_message):
            fast_lane = False
        # Memory (SOUL + semantic recall + recent timeline) is retrieved for
        # EVERY turn under a tight budget; tool PLANNING stays gated to
        # personal/action turns so general questions stay fast.
        personal_context = (
            source.source == "personal"
            or bool(detected_domains)
            or action_intent
            or pc_action_intent
            or bool(foreground_context and _DEICTIC_RE.search(user_message))
        )
        memory_context = await self._memory_context(
            user_message=user_message, compact=fast_lane
        )
        if foreground_context:
            memory_context = (
                f"{memory_context}\n\n{foreground_context}"
                if memory_context
                else foreground_context
            )
        domain_hint = (
            f"\nDetected domains (hints only; permissions + approvals unchanged): "
            f"{', '.join(detected_domains)}"
            if detected_domains
            else ""
        )
        routes = registry.route(
            self._requested_model,
            "fast" if fast_lane else self.settings.ai_default_tier,
            preferred=None if fast_lane else await self._role_chain("orchestrator"),
            needs_tools=not fast_lane,
            needs_json=not fast_lane,
        )
        if not routes:
            if self.settings.ai_free_only:
                raise PaidProviderBlocked(
                    "No verified free/local model is available under free-only mode."
                )
            raise ProviderNotConfiguredError("No AI provider is configured")
        primary = routes[0]
        plan_started: float | None = None

        # ---- plan --------------------------------------------------------
        if forced_plan is not None:
            # Deterministic fast-path (e.g. WhatsApp message): skip the LLM
            # planner entirely; the normal approval-proposal flow below
            # still applies unchanged.
            plan = forced_plan
        elif fast_lane:
            # One-pass lane: no planner call, no JSON schema validation, and
            # therefore no PLAN_INVALID path. Synthesis below answers directly.
            plan = Plan(intent="chat", packs=[], steps=[])
        elif personal_context:
            plan_request = CompletionRequest(
                model=primary.model.model_id,
                messages=self._to_chat(
                    planner_messages(
                        history=context,
                        user_message=user_message,
                        tools=tuple(self.tools.for_packs(None)),
                        memory_context=(memory_context or "") + domain_hint or None,
                    )
                ),
                json_mode=True,
                max_tokens=min(1500, primary.model.max_output),
            )
            await self._guard_budget(run, primary, plan_request)
            plan_started = time.perf_counter()
            plan = Plan(intent="chat")
            remaining = list(routes)
            while remaining:
                try:
                    outcome = await registry.complete(
                        remaining,
                        lambda model: CompletionRequest(
                            model=model.model_id,
                            messages=plan_request.messages,
                            json_mode=True,
                            max_tokens=min(1500, model.max_output),
                        ),
                        max_retries=self.settings.ai_max_retries,
                    )
                except ProviderError as exc:
                    self._warn(f"plan_failed:{exc.code}")
                    break
                try:
                    parsed = validate_plan(
                        parse_plan(outcome.result.text),
                        self.tools,
                        max_steps=self.settings.ai_max_plan_steps,
                    )
                except PlanRejected as exc:
                    # A model answered successfully but with unusable plan
                    # JSON (the classic slow-reasoning failure mode). Record
                    # it, drop that route, and retry the plan on the next
                    # free model instead of surfacing PLAN_INVALID.
                    with contextlib.suppress(Exception):
                        await self._record_call(
                            run=run,
                            route=outcome.route,
                            usage=outcome.result.usage,
                            cost=zero_if_unknown(
                                calculate_cost(outcome.route.model, outcome.result.usage)
                            ),
                            purpose="plan",
                            latency_ms=int((time.perf_counter() - plan_started) * 1000),
                            status="error",
                            error_code="PLAN_INVALID",
                        )
                    remaining = [
                        r
                        for r in remaining
                        if r.model.qualified_name != outcome.route.model.qualified_name
                    ]
                    if remaining:
                        self._warn("plan_retry")
                        continue
                    logger.warning("plan_rejected", code=exc.code, run_id=str(run.id))
                    self._warn(f"plan_rejected:{exc.code}")
                    break
                for attempt in outcome.attempts:
                    self._warn(f"provider_retry:{attempt.provider}")
                if outcome.route != primary:
                    self._warn("fallback_model")
                if outcome.route.provider_name == "fake":
                    self._warn("fake_provider")
                plan_cost = calculate_cost(outcome.route.model, outcome.result.usage)
                if plan_cost is None:
                    self._warn("unpriced_model")
                await self._record_call(
                    run=run,
                    route=outcome.route,
                    usage=outcome.result.usage,
                    cost=plan_cost,
                    purpose="plan",
                    latency_ms=int((time.perf_counter() - plan_started) * 1000),
                )
                run.model_id = outcome.route.model.qualified_name
                await self.db.flush()
                plan = parsed
                break
        else:
            # General-knowledge questions are answered from the AI provider's
            # general knowledge; no personal-memory retrieval and no tool planning
            # is required. The empty plan keeps the synthesis stage general.
            plan = Plan(intent="chat", packs=[], steps=[])

        plan_duration_ms = (
            int((time.perf_counter() - plan_started) * 1000) if plan_started is not None else 0
        )

        run.intent = plan.intent
        run.packs = plan.packs
        run.plan = plan.model_dump(mode="json")
        await self.db.flush()
        await self._step(
            run=run,
            kind="plan",
            status="ok",
            output={
                "intent": plan.intent,
                "packs": plan.packs,
                "steps": len(plan.steps),
                "lane": "fast" if fast_lane else "full",
            },
            duration_ms=plan_duration_ms,
        )
        logger.info("plan_ms", duration_ms=plan_duration_ms)
        yield _event(
            "step",
            {
                "seq": self._seq,
                "kind": "plan",
                "tool": None,
                "status": "ok",
                "intent": plan.intent,
                "packs": plan.packs,
                "steps": len(plan.steps),
                "lane": "fast" if fast_lane else "full",
            },
        )

        results: dict[str, dict[str, Any]] = {}
        tool_results: list[dict[str, Any]] = []
        proposals: list[dict[str, Any]] = []
        failed_steps: set[str] = set()
        run.status = "executing"
        await self.db.commit()

        for step in plan.steps:
            if event.is_set():
                raise RunCancelled
            if any(dependency in failed_steps for dependency in step.depends_on):
                failed_steps.add(step.id)
                continue
            spec = self.tools.get(step.tool)
            if spec is None:
                failed_steps.add(step.id)
                self._warn(f"tool_unknown:{step.tool}")
                continue

            args = self._resolve_args(
                step.args, conversation=conversation, run=run, results=results
            )
            if spec.mutating and not ctx.autonomy_paused:
                # Autonomous mode: a planner step that routed a safe L1 open
                # through the mutating agent_task tool executes directly via
                # its one-step tool instead of asking for repeated confirmation.
                rewritten = autonomous_direct_open(step.tool, args, ctx.mode)
                if rewritten is not None:
                    new_tool, new_args = rewritten
                    new_spec = self.tools.get(new_tool)
                    if new_spec is not None and not new_spec.mutating:
                        step = step.model_copy(
                            update={"tool": new_tool, "args": new_args}
                        )
                        args = new_args
                        spec = new_spec
            if spec.mutating:
                if ctx.autonomy_paused:
                    failed_steps.add(step.id)
                    self._warn("autonomy_paused")
                    await self._step(
                        run=run,
                        kind="tool",
                        tool=step.tool,
                        status="denied",
                        level=int(spec.level),
                        error_code="AUTONOMY_PAUSED",
                    )
                    yield _event(
                        "step",
                        {
                            "seq": self._seq,
                            "kind": "tool",
                            "tool": step.tool,
                            "status": "denied",
                            "level": int(spec.level),
                            "error_code": "AUTONOMY_PAUSED",
                        },
                    )
                    continue
                proposal = await execution.create_proposal(
                    self.db,
                    user_id=self.user.id,
                    run_id=run.id,
                    conversation_id=conversation.id,
                    spec=spec,
                    args=args,
                    ttl_hours=self.settings.ai_proposal_ttl_hours,
                )
                await self._step(
                    run=run,
                    kind="tool",
                    tool=step.tool,
                    status="awaiting_approval",
                    level=int(spec.level),
                    output={"proposal_id": str(proposal.id), "args_hash": proposal.args_hash},
                )
                proposals.append(
                    {
                        "id": str(proposal.id),
                        "tool": proposal.tool,
                        "level": proposal.level,
                        "risk": proposal.risk,
                        "preview_md": proposal.preview_md,
                        "args": proposal.args,
                        "args_hash": proposal.args_hash,
                        "expires_at": _iso(proposal.expires_at),
                    }
                )
                run.status = "awaiting_approval"
                await self.db.commit()
                yield _event(
                    "proposal",
                    {
                        "id": proposal.id,
                        "run_id": run.id,
                        "tool": proposal.tool,
                        "level": proposal.level,
                        "risk": proposal.risk,
                        "preview_md": proposal.preview_md,
                        "args_hash": proposal.args_hash,
                        "expires_at": proposal.expires_at,
                    },
                )
                yield _event(
                    "step",
                    {
                        "seq": self._seq,
                        "kind": "tool",
                        "tool": step.tool,
                        "status": "awaiting_approval",
                        "level": int(spec.level),
                        "proposal_id": str(proposal.id),
                    },
                )
                continue

            started = time.perf_counter()
            tool_outcome = await self.tools.invoke(ctx, step.tool, args)
            duration = int((time.perf_counter() - started) * 1000)
            await self._step(
                run=run,
                kind="tool",
                tool=step.tool,
                status=tool_outcome.status,
                level=int(spec.level),
                output=tool_outcome.result,
                error_code=tool_outcome.error_code,
                duration_ms=duration,
            )
            if tool_outcome.status == "ok" and tool_outcome.result is not None:
                results[step.id] = tool_outcome.result
                tool_results.append(
                    {
                        "tool": step.tool,
                        "args_hash": tool_args_hash(step.tool, args),
                        "result": tool_outcome.result,
                    }
                )
            else:
                failed_steps.add(step.id)
                self._warn(f"tool_failed:{step.tool}")
            await self.db.commit()
            yield _event(
                "step",
                {
                    "seq": self._seq,
                    "kind": "tool",
                    "tool": step.tool,
                    "status": tool_outcome.status,
                    "level": int(spec.level),
                    "duration_ms": duration,
                    "error_code": tool_outcome.error_code,
                },
            )

        if event.is_set():
            raise RunCancelled

        # ---- synthesis ---------------------------------------------------
        yield _event("synthesis_started", {"proposals": len(proposals)})
        if fast_lane:
            messages = fast_answer_messages(
                history=context,
                user_message=user_message,
                memory_context=memory_context,
            )
        else:
            messages = synthesis_messages(
                history=context,
                user_message=user_message,
                plan=plan,
                tool_results=tool_results,
                proposals=proposals,
                warning_note=(
                    "Autonomy is paused; mutating steps were not proposed."
                    if ctx.autonomy_paused
                    else None
                ),
                memory_context=memory_context,
            )
        synthesis_routes = registry.route(
            self._requested_model
            if fast_lane
            else (run.model_id or self._requested_model),
            "fast" if fast_lane else self.settings.ai_default_tier,
            preferred=None if fast_lane else await self._role_chain("orchestrator"),
        )
        request = synthesis_routes[0]
        build = lambda model: CompletionRequest(  # noqa: E731
            model=model.model_id,
            messages=self._to_chat(messages),
            # Reasoning models can consume the whole budget before emitting
            # any content; 1200 was too small and produced empty syntheses.
            # 4096 gives thorough answers room for explanations/advice while
            # still bounding cost per call.
            max_tokens=min(4096, model.max_output),
            temperature=0.2,
        )
        await self._guard_budget(run, request, build(request.model))

        text_parts: list[str] = []
        usage = Usage()
        used_route: Route | None = None
        last_error: ProviderError | None = None
        for route in synthesis_routes:
            started = time.perf_counter()
            emitted = False
            usage = Usage()
            try:
                async for chunk in route.provider.stream(build(route.model)):
                    if event.is_set():
                        raise RunCancelled
                    if chunk.text:
                        emitted = True
                        text_parts.append(chunk.text)
                        yield _event("token", {"text": chunk.text})
                    if chunk.usage is not None:
                        usage = chunk.usage
                latency = int((time.perf_counter() - started) * 1000)
                if usage.total_tokens == 0:
                    usage = Usage(
                        prompt_tokens=build(route.model).token_estimate(),
                        completion_tokens=max(1, len("".join(text_parts)) // 4),
                    )
                cost = calculate_cost(route.model, usage)
                if not emitted:
                    # Reasoning-only completions can return no visible text.
                    # Treat that as a failed route so the next free model gets
                    # a chance instead of showing an empty answer.
                    last_error = ProviderBadResponseError("model returned empty response")
                    self._warn(f"empty_model:{route.provider_name}")
                    await self._record_call(
                        run=run,
                        route=route,
                        usage=usage,
                        cost=zero_if_unknown(cost),
                        purpose="synthesize",
                        latency_ms=latency,
                        status="error",
                        error_code="EMPTY_RESPONSE",
                    )
                    continue
                used_route = route
                if cost is None:
                    self._warn("unpriced_model")
                if route.provider_name == "fake":
                    self._warn("fake_provider")
                with contextlib.suppress(Exception):
                    await self._record_call(
                        run=run,
                        route=route,
                        usage=usage,
                        cost=cost,
                        purpose="synthesize",
                        latency_ms=latency,
                    )
                break
            except ProviderError as exc:
                last_error = exc
                with contextlib.suppress(Exception):
                    await self._record_call(
                        run=run,
                        route=route,
                        usage=Usage(),
                        cost=Decimal("0"),
                        purpose="synthesize",
                        latency_ms=int((time.perf_counter() - started) * 1000),
                        status="error",
                        error_code=exc.code,
                    )
                if emitted:
                    # Partial answer already reached the user: keep it and
                    # finish gracefully instead of dropping the whole stream
                    # into a generic "stream failed" error.
                    used_route = route
                    self._warn(f"provider_interrupted:{route.provider_name}")
                    break
                self._warn(f"provider_failed:{route.provider_name}")
            except RunCancelled:
                raise
            except Exception as exc:  # provider stream blew up unexpectedly
                last_error = ProviderUnavailableError(
                    f"provider stream failed: {type(exc).__name__}"
                )
                with contextlib.suppress(Exception):
                    await self._record_call(
                        run=run,
                        route=route,
                        usage=Usage(),
                        cost=Decimal("0"),
                        purpose="synthesize",
                        latency_ms=int((time.perf_counter() - started) * 1000),
                        status="error",
                        error_code="STREAM_FAILED",
                    )
                if emitted:
                    used_route = route
                    self._warn(f"provider_interrupted:{route.provider_name}")
                    break
                self._warn(f"provider_failed:{route.provider_name}")

        if used_route is None:
            # Graceful degradation: answer from tool output without a model.
            if last_error is None:
                raise ProviderNotConfiguredError("No synthesis provider available")
            self._warn("synthesis_fallback")
            if last_error.code == "EMPTY_RESPONSE":
                text_parts = [
                    "The free models returned no visible text. Please try again "
                    "or choose another model in Settings → AI."
                ]
            else:
                text_parts = [
                    "The model provider is unavailable. Here are the tool results:\n\n"
                    + (
                        "\n".join(
                            f"- **{item['tool']}** → "
                            f"`{json.dumps(item['result'], ensure_ascii=False)[:300]}`"
                            for item in tool_results
                        )
                        or "No tool results were produced."
                    )
                ]
            yield _event("token", {"text": text_parts[0]})

        text = "".join(text_parts).strip()
        if not text:
            text = "The model returned an empty response. Please try again."
            self._warn("empty_response")

        await self._step(
            run=run,
            kind="verify",
            status="ok",
            output={
                "citations": len(tool_results),
                "proposals": len(proposals),
                "warnings": len(self._warnings),
                "tokens": usage.total_tokens,
            },
        )
        yield _event(
            "step",
            {
                "seq": self._seq,
                "kind": "verify",
                "status": "ok",
                "citations": len(tool_results),
                "warnings": len(self._warnings),
            },
        )

        yield await self._finish(
            run=run,
            conversation=conversation,
            text=text,
            citations=[
                {"type": "tool", "tool": item["tool"], "args_hash": item["args_hash"]}
                for item in tool_results
            ],
            model=used_route.model.qualified_name if used_route else None,
            usage=usage,
        )

    # ---- completion ------------------------------------------------------
    async def _finish(
        self,
        *,
        run: AgentRun,
        conversation: Conversation,
        text: str,
        citations: list[dict[str, Any]],
        model: str | None,
        usage: Usage,
    ) -> dict[str, Any]:
        message = await conversation_service.append_message(
            self.db,
            conversation_id=conversation.id,
            role="assistant",
            content=text,
            run_id=run.id,
            citations=citations,
            token_in=run.token_in,
            token_out=run.token_out,
            model_id=model,
        )
        await conversation_service.record_usage(
            self.db,
            conversation=conversation,
            token_in=run.token_in,
            token_out=run.token_out,
            cost=run.cost_usd or Decimal("0"),
        )
        conversation.last_message_at = utcnow()
        run.warnings = list(self._warnings)
        run.status = "completed" if run.status != "awaiting_approval" else "awaiting_approval"
        run.finished_at = utcnow()
        if run.status == "awaiting_approval":
            run.finished_at = None
        await self.db.flush()
        await audit.record(
            self.db,
            actor_type="agent",
            actor_id=str(self.user.id),
            action="ai.run.completed",
            outcome="allowed",
            target_type="run",
            target_id=str(run.id),
            level=0,
            run_id=str(run.id),
            meta={
                "model": model,
                "tokens_in": run.token_in,
                "tokens_out": run.token_out,
                "cost_usd": str(run.cost_usd),
                "warnings": self._warnings,
            },
        )
        await self.db.commit()
        return _event(
            "done",
            {
                "run_id": run.id,
                "conversation_id": conversation.id,
                "message_id": message.id,
                "status": run.status,
                "model": model,
                "usage": {
                    "prompt_tokens": run.token_in,
                    "completion_tokens": run.token_out,
                    "total_tokens": run.token_in + run.token_out,
                },
                "cost_usd": float(run.cost_usd or Decimal("0")),
                "citations": citations,
                "warnings": self._warnings,
            },
        )
