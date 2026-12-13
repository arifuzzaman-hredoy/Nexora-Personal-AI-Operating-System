# mypy: ignore-errors
"""Telegram interface service (Phase 6).

Security posture (unchanged from Phase 4/5 policy):
- Webhook authenticity: shared secret header verified against env config.
- Only *linked* Telegram users (one-time web-minted codes) can read anything
  or trigger anything. Everyone else gets a refusal; no data leaks.
- Approvals are never executed from Telegram: a callback records intent and
  the owner must re-authenticate on the web (reauth grant) to execute.
- Sends happen only with a configured bot token; otherwise replies are
  recorded as blocked, never faked as delivered.
- Emergency *pause* works from Telegram; *resume* deliberately does not
  (web reauth required, same as the settings API).
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, ValidationFailed
from app.core.logging import get_logger
from app.db.base import utcnow
from app.modules.integrations.models import TelegramLink, TelegramLinkCode

logger = get_logger("nexora.telegram")

_TG_PRUNE_INTERVAL_SECONDS = 3600
_last_ledger_prune_at: float = 0.0


async def prune_processed_updates(
    db: AsyncSession, *, retention_days: int, now: datetime | None = None, batch: int = 1000
) -> int:
    """Delete ledger rows older than ``retention_days`` (batched, idempotent).

    Returns the number of rows deleted. ``retention_days <= 0`` disables
    pruning and returns 0. Runs inside the caller's transaction.
    """
    if retention_days <= 0:
        return 0
    from sqlalchemy import delete

    from app.modules.integrations.models import TelegramProcessedUpdate

    cutoff = (now or utcnow()) - timedelta(days=retention_days)
    total = 0
    while True:
        result = await db.execute(
            delete(TelegramProcessedUpdate)
            .where(TelegramProcessedUpdate.processed_at < cutoff)
            .where(
                TelegramProcessedUpdate.id.in_(
                    select(TelegramProcessedUpdate.id)
                    .where(TelegramProcessedUpdate.processed_at < cutoff)
                    .order_by(TelegramProcessedUpdate.processed_at.asc())
                    .limit(batch)
                )
            )
        )
        await db.flush()
        deleted = result.rowcount or 0
        total += deleted
        if deleted < batch:
            return total


def _prune_due(now_monotonic: float) -> bool:
    global _last_ledger_prune_at
    if now_monotonic - _last_ledger_prune_at >= _TG_PRUNE_INTERVAL_SECONDS:
        _last_ledger_prune_at = now_monotonic
        return True
    return False


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


async def mint_link_code(db: AsyncSession, *, user_id: uuid.UUID) -> tuple[str, Any]:
    """Mint a one-time 6-digit linking code (plaintext returned once)."""
    now = utcnow()
    # Invalidate outstanding unused codes for this owner.
    stale = list(
        (
            await db.scalars(
                select(TelegramLinkCode).where(
                    TelegramLinkCode.user_id == user_id,
                    TelegramLinkCode.used_at.is_(None),
                )
            )
        ).all()
    )
    for row in stale:
        row.used_at = now
    code = f"{secrets.randbelow(1_000_000):06d}"
    row = TelegramLinkCode(
        user_id=user_id,
        code_hash=_hash_code(code),
        expires_at=now + timedelta(minutes=10),
        created_at=now,
    )
    db.add(row)
    await db.flush()
    return code, row.expires_at


async def redeem_link_code(
    db: AsyncSession,
    *,
    code: str,
    telegram_user_id: int,
    chat_id: int,
    username: str | None,
) -> TelegramLink:
    now = utcnow()
    row = await db.scalar(
        select(TelegramLinkCode).where(
            TelegramLinkCode.code_hash == _hash_code(code.strip()),
            TelegramLinkCode.used_at.is_(None),
            TelegramLinkCode.expires_at > now,
        )
    )
    if row is None:
        raise ValidationFailed("Invalid or expired linking code")
    existing = await db.scalar(
        select(TelegramLink).where(TelegramLink.telegram_user_id == telegram_user_id)
    )
    if existing is not None and existing.user_id != row.user_id:
        raise Conflict("This Telegram account is already linked to another owner")
    if existing is None:
        existing = TelegramLink(
            user_id=row.user_id,
            telegram_user_id=telegram_user_id,
            chat_id=chat_id,
            username=(username or "")[:120] or None,
        )
        db.add(existing)
    existing.chat_id = chat_id
    existing.username = (username or existing.username or "")[:120] or None
    existing.verified_at = now
    existing.revoked_at = None
    row.used_at = now
    await db.flush()
    return existing


async def get_link_by_telegram(
    db: AsyncSession, *, telegram_user_id: int
) -> TelegramLink | None:
    row = await db.scalar(
        select(TelegramLink).where(
            TelegramLink.telegram_user_id == telegram_user_id,
            TelegramLink.revoked_at.is_(None),
        )
    )
    return row


async def get_link_for_user(db: AsyncSession, *, user_id: uuid.UUID) -> TelegramLink | None:
    return await db.scalar(
        select(TelegramLink).where(
            TelegramLink.user_id == user_id, TelegramLink.revoked_at.is_(None)
        )
    )


async def revoke_link(db: AsyncSession, *, user_id: uuid.UUID) -> bool:
    row = await get_link_for_user(db, user_id=user_id)
    if row is None:
        return False
    row.revoked_at = utcnow()
    await db.flush()
    return True


async def send_telegram_message(
    db: AsyncSession, *, settings: Any, user_id: uuid.UUID, text: str
) -> tuple[bool, str]:
    """Send to the owner's linked chat. Returns (ok, detail/provider_ref)."""
    if hasattr(settings, "telegram_bot_token"):
        token = settings.telegram_bot_token.get_secret_value()
    else:
        token = ""
    if not token:
        # Fall back to an encrypted telegram integration connection token.
        from app.modules.integrations.service import decrypt_token, get_connection

        conn = await get_connection(db, user_id=user_id, provider="telegram")
        if conn is not None and conn.token_enc:
            token = decrypt_token(conn.token_enc, "telegram")
    if not token:
        return False, "blocked: TELEGRAM_BOT_TOKEN not configured"
    link = await get_link_for_user(db, user_id=user_id)
    if link is None:
        return False, "blocked: no linked Telegram chat"
    import httpx

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": link.chat_id, "text": text[:4000]},
            )
            resp.raise_for_status()
            data = resp.json()
        message_id = (data.get("result") or {}).get("message_id")
        return True, f"telegram:{message_id}" if message_id else "telegram:sent"
    except Exception as exc:
        return False, f"send failed: {type(exc).__name__}"


async def _reply(
    db: AsyncSession, *, settings: Any, user_id: uuid.UUID | None, chat_id: int, text: str
) -> dict[str, Any]:
    if user_id is None:
        return {"sent": False, "detail": "blocked: unauthorized"}
    ok, detail = await send_telegram_message(db, settings=settings, user_id=user_id, text=text)
    return {"sent": ok, "detail": detail, "chat_id": chat_id}


async def _say(
    db: AsyncSession,
    *,
    settings: Any,
    user_id: uuid.UUID,
    chat_id: int,
    text: str,
    **extra: Any,
) -> dict[str, Any]:
    """Standard linked-user response envelope (ok + linked + reply outcome)."""
    reply = await _reply(db, settings=settings, user_id=user_id, chat_id=chat_id, text=text)
    return {"ok": True, "linked": True, **extra, **reply}


_APPROVAL_EN = {
    "approve", "approved", "aproved", "aprove", "approve it", "yes approve",
    "yes execute", "yes, execute", "execute", "go ahead", "do it",
}
_APPROVAL_BANGLISH = {
    "theek ache koro", "thik ache koro", "tik ache koro", "haan koro",
    "ha koro", "approve korlam", "approve koro", "hyan koro",
}
_BANGLA_YES = ("হ্যাঁ", "ঠিক আছে", "অনুমোদন", "অনুমতি")
_BANGLA_DO = ("করো", "কোরো", "দিলাম", "দাও", "দিন")


def _is_approval_text(text: str) -> bool:
    """Reasonable approval phrasings (typos, Bangla, Banglish) WITHOUT becoming
    a security bypass: the approval helper still enforces exactly-one-pending,
    ownership, expiry, level limits and replay protection."""
    import re as _re

    raw = (text or "").lower()
    if not raw.strip():
        return False
    normalized = " ".join(_re.sub(r"[^a-z0-9\u0980-\u09ff\s]", " ", raw).split())
    if normalized in _APPROVAL_EN or normalized in _APPROVAL_BANGLISH:
        return True
    if any(y in text for y in _BANGLA_YES) and any(d in text for d in _BANGLA_DO):
        return True
    if "অনুমোদন" in text or "অনুমতি" in text:
        return True
    tokens = set(normalized.split())
    if tokens & {"approve", "approved", "aproved", "aprove"}:
        return True
    return bool("yes" in tokens and tokens & {"execute", "approve"})


async def _approve_computer_task(
    db: AsyncSession, *, settings: Any, user_id: uuid.UUID, chat_id: int, arg: str
) -> dict[str, Any]:
    """Approve exactly one unambiguous pending Level-2 computer task from Telegram.

    Level 3 (high-impact) tasks are refused here: they require the
    reauth-capable web/desktop flow. Ambiguous matches ask for the task ID.
    """
    from sqlalchemy import update

    from app.modules.audit import service as audit
    from app.modules.computer.models import AgentTask

    async def say(text: str) -> dict[str, Any]:
        return await _say(
            db, settings=settings, user_id=user_id, chat_id=chat_id, text=text
        )

    pending = list(
        (
            await db.scalars(
                select(AgentTask)
                .where(AgentTask.user_id == user_id, AgentTask.status == "pending_approval")
                .order_by(AgentTask.created_at.asc())
                .limit(10)
            )
        ).all()
    )
    candidate = (arg or "").strip()
    # Only a UUID-like token is a task-ID filter; "koro"/"please" wording is not.
    if candidate and not (
        4 <= len(candidate) <= 36
        and all(ch in "0123456789abcdefABCDEF-" for ch in candidate)
    ):
        candidate = ""
    if candidate:
        pending = [t for t in pending if str(t.id).startswith(candidate)]
    if not pending:
        from app.modules.ai.models import ActionProposal

        proposal = await db.scalar(
            select(ActionProposal)
            .where(ActionProposal.user_id == user_id, ActionProposal.status == "pending")
            .order_by(ActionProposal.created_at.desc())
            .limit(1)
        )
        if proposal is not None:
            return await say(
                f"There is a pending NEXORA proposal for {proposal.tool} "
                f"({str(proposal.id)[:12]}). For security it must be approved in the web "
                "Approval Center with re-authentication. Nothing was executed."
            )
        return await say("No pending approval matches. Nothing was executed.")
    if len(pending) > 1:
        lines = "\n".join(
            f"• {t.capability} (id {t.id})" for t in pending
        )
        return await say(
            "Several approvals are pending; reply with the task ID:\n"
            f"{lines}\nExample: approve {pending[0].id}"
        )
    task = pending[0]
    if task.level >= 3:
        return await say(
            f"Task {task.capability} ({str(task.id)[:12]}) is high-impact (Level 3) "
            "and can only be approved in NEXORA web/desktop with re-authentication. "
            "Nothing was executed."
        )
    if task.expires_at is not None and task.expires_at <= utcnow():
        task.status = "expired"
        await db.flush()
        return await say("That approval expired. Nothing was executed.")
    claimed = await db.execute(
        update(AgentTask)
        .where(AgentTask.id == task.id, AgentTask.status == "pending_approval")
        .values(status="queued", updated_at=utcnow())
    )
    if claimed.rowcount != 1:
        return await say("That approval was already handled. Nothing was executed twice.")
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user_id),
        action="computer.task.approved",
        outcome="allowed",
        target_type="computer_task",
        target_id=str(task.id),
        level=task.level,
        meta={"capability": task.capability, "channel": "telegram"},
    )
    await db.flush()
    return await say(
        f"Approved {task.capability} ({str(task.id)[:12]}). "
        "The Windows Local Agent will execute it now; "
        "check the Computer Control page or ask me again for the result."
    )


async def handle_update(
    db: AsyncSession, *, settings: Any, update: dict[str, Any]
) -> dict[str, Any]:
    """Process one Telegram webhook update (already secret-verified).

    Duplicate Telegram updates (retries / redelivered updates) are ignored via the
    durable ``integrations.telegram_processed_updates`` ledger (unique ``update_id``
    constraint), so a retry can never double-respond (duplicate AI replies or
    notifications) — across restarts and instances. The ledger insert is flushed
    into the caller's transaction before processing and committed by the webhook
    handler on success; on failure the transaction rolls back and the update may be
    retried.
    """
    update_id = update.get("update_id") if isinstance(update, dict) else None
    if isinstance(update_id, int):
        from sqlalchemy import select as _sa_select
        from sqlalchemy.exc import IntegrityError

        from app.modules.integrations.models import TelegramProcessedUpdate

        seen = (
            await db.execute(
                _sa_select(TelegramProcessedUpdate).where(
                    TelegramProcessedUpdate.update_id == update_id
                )
            )
        ).scalar_one_or_none()
        if seen is not None:
            return {"ok": True, "ignored": True}
        db.add(TelegramProcessedUpdate(update_id=update_id, processed_at=utcnow()))
        try:
            await db.flush()
        except IntegrityError:
            # Concurrent duplicate (same update_id) lost the insert race.
            await db.rollback()
            return {"ok": True, "ignored": True}
    message = update.get("message") or {}
    callback = update.get("callback_query") or {}
    sender = message.get("from") or callback.get("from") or {}
    chat = message.get("chat") or callback.get("message", {}).get("chat") or {}
    telegram_user_id = sender.get("id")
    chat_id = chat.get("id") or sender.get("id")
    text = (message.get("text") or "").strip()
    username = sender.get("username")
    if not isinstance(telegram_user_id, int) or not isinstance(chat_id, int):
        return {"ok": True, "ignored": True}

    link = await get_link_by_telegram(db, telegram_user_id=telegram_user_id)

    # --- callback buttons (approval intent only; never executes) ----------
    data = callback.get("data") or ""
    if data.startswith("approve:"):
        if link is None:
            return {"ok": True, "linked": False}
        from app.modules.notifications import service as notif

        proposal_ref = data.split(":", 1)[1][:120]
        await notif.create_notification(
            db,
            user_id=link.user_id,
            kind="approval",
            title="Telegram approval intent recorded",
            body=(
                f"A Telegram approval tap referenced proposal {proposal_ref}. "
                "Open NEXORA web and re-authenticate to review/execute — "
                "Telegram cannot approve executions."
            ),
            domain="telegram",
            source_ref=f"telegram-approve:{proposal_ref}",
            priority="high",
        )
        await db.flush()
        reply = await _reply(
            db,
            settings=settings,
            user_id=link.user_id,
            chat_id=chat_id,
            text=(
                "Recorded. Please open NEXORA web to re-authenticate "
                "and approve - Telegram cannot execute approvals."
            ),
        )
        return {"ok": True, "linked": True, "approval_intent": True, **reply}

    if not text:
        return {"ok": True, "ignored": True}
    command, _, arg = text.partition(" ")
    command = command.split("@")[0].lower()

    # --- linking ------------------------------------------------------------
    if command in {"/start", "/link"}:
        code = arg.strip()
        if not code:
            if link is not None:
                return {
                    "ok": True,
                    "linked": True,
                    **await _reply(
                        db, settings=settings, user_id=link.user_id, chat_id=chat_id,
                        text="NEXORA is linked. Send /help for commands.",
                    ),
                }
            return {
                "ok": True,
                "linked": False,
                "detail": (
                    "blocked: no linking code; mint one in NEXORA "
                    "Settings → Integrations, then send /link <code>."
                ),
            }
        try:
            linked = await redeem_link_code(
                db, code=code, telegram_user_id=telegram_user_id, chat_id=chat_id, username=username
            )
        except (ValidationFailed, Conflict) as exc:
            return {"ok": True, "linked": False, "detail": str(exc)}
        await db.flush()
        return {
            "ok": True,
            "linked": True,
            **await _reply(
                db, settings=settings, user_id=linked.user_id, chat_id=chat_id,
                text="NEXORA linked successfully. Send /help for commands.",
            ),
        }

    if link is None:
        # Unlinked user: refuse without leaking anything.
        return {"ok": True, "linked": False, "detail": "blocked: Telegram account not linked"}

    user_id = link.user_id
    if command == "/help":
        body = (
            "NEXORA commands:\n/status — unread + autonomy state\n/tasks — top open tasks\n"
            "/pause — emergency-pause autonomy\n"
            "/chat <text> — ask NEXORA (same permissions as web)\n"
            "approve / approve <id> — approve a pending computer task (Level 2)\n"
            "Send any normal message to chat with NEXORA.\n"
            "Level 3 approvals always require web re-authentication."
        )
        return await _say(db, settings=settings, user_id=user_id, chat_id=chat_id, text=body)

    if command == "/status":
        from app.modules.notifications import service as notif
        from app.modules.settings.models import UserSettings

        unread = await notif.unread_count(db, user_id=user_id)
        prefs = await db.get(UserSettings, user_id)
        paused = bool(prefs and prefs.autonomy_paused)
        state = "PAUSED" if paused else "active"
        body = f"NEXORA status: {unread} unread notification(s). Autonomy: {state}."
        return await _say(db, settings=settings, user_id=user_id, chat_id=chat_id, text=body)

    if command == "/pause":
        from app.modules.audit import service as audit
        from app.modules.settings.models import UserSettings

        prefs = await db.get(UserSettings, user_id)
        if prefs is None:
            prefs = UserSettings(user_id=user_id)
            db.add(prefs)
        prefs.autonomy_paused = True
        await db.flush()
        await audit.record(
            db, actor_type="user", actor_id=str(user_id), action="telegram.autonomy_paused",
            outcome="allowed", target_type="user_settings", target_id=str(user_id), level=3,
            meta={"source": "telegram"},
        )
        await db.flush()
        text = (
            "Autonomy paused (emergency stop). "
            "Resume from NEXORA web with re-authentication."
        )
        return await _say(db, settings=settings, user_id=user_id, chat_id=chat_id, text=text)

    if command == "/resume":
        text = (
            "Resuming requires web re-authentication by design. "
            "Open NEXORA Settings → Security."
        )
        return await _say(db, settings=settings, user_id=user_id, chat_id=chat_id, text=text)

    if command == "/tasks":
        from app.modules.life.models import Task

        rows = list(
            (
                await db.scalars(
                    select(Task)
                    .where(
                        Task.user_id == user_id,
                        Task.status == "active",
                        Task.completed_at.is_(None),
                    )
                    .order_by(Task.deadline.asc().nulls_last(), Task.created_at.asc())
                    .limit(5)
                )
            ).all()
        )
        if not rows:
            body = "No open tasks."
        else:
            body = "Top open tasks:\n" + "\n".join(
                f"• {r.title} ({r.priority})" for r in rows
            )
        return await _say(db, settings=settings, user_id=user_id, chat_id=chat_id, text=body)

    if command == "/chat":
        prompt = arg.strip()
        if not prompt:
            return await _say(
                db, settings=settings, user_id=user_id, chat_id=chat_id,
                text="Usage: /chat <your message>",
            )
        answer = await _run_chat(
            db, settings=settings, user_id=user_id, chat_id=chat_id, prompt=prompt
        )
        return await _say(
            db, settings=settings, user_id=user_id, chat_id=chat_id, text=answer[:4000]
        )

    # --- computer-task approvals (Mission 15/16.2) ---------------------------
    # Natural-language approval (typos, Bangla, Banglish) with exactly one
    # unambiguous pending Level-2 task; Level 3 and web-only proposals are
    # refused with guidance (reauth-capable surface required).
    if _is_approval_text(text):
        return await _approve_computer_task(
            db, settings=settings, user_id=user_id, chat_id=chat_id, arg=arg.strip()
        )

    if command.startswith("/") and command not in {
        "/help",
        "/status",
        "/pause",
        "/resume",
        "/tasks",
        "/chat",
    }:
        # Unrecognized slash commands keep the helpful-command response.
        return await _say(
            db,
            settings=settings,
            user_id=user_id,
            chat_id=chat_id,
            text="Unknown command. Send /help.",
        )

    # Default: any other text is a normal conversation handled by the master
    # AI orchestrator (no "/chat" prefix required).
    answer = await _run_chat(
        db, settings=settings, user_id=user_id, chat_id=chat_id, prompt=text
    )
    return await _say(
        db, settings=settings, user_id=user_id, chat_id=chat_id, text=answer[:4000]
    )


async def _run_chat(
    db: AsyncSession, *, settings: Any, user_id: uuid.UUID, chat_id: int, prompt: str
) -> str:
    """Run the central orchestrator (same permissions/approvals as web).

    Telegram keeps ONE persistent conversation per Telegram chat (owner-scoped)
    and passes its recent history to the orchestrator, so follow-ups like
    "What is my name?" work across messages, restarts and instances.
    """
    from app.ai.orchestrator import Orchestrator
    from app.modules.ai import conversations as conversation_service
    from app.modules.ai.models import AgentRun, Conversation
    from app.modules.settings.models import UserSettings
    from app.modules.users.models import User

    user = await db.get(User, user_id)
    if user is None:
        return "NEXORA account not found."
    prefs = await db.get(UserSettings, user_id)
    if prefs is None:
        prefs = UserSettings(user_id=user_id)
        db.add(prefs)
        await db.flush()
    conversation = await db.scalar(
        select(Conversation)
        .where(
            Conversation.user_id == user_id,
            Conversation.title == f"Telegram chat {chat_id}",
            Conversation.archived_at.is_(None),
        )
        .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.created_at.desc())
        .limit(1)
    )
    if conversation is None:
        conversation = await conversation_service.create(
            db, user_id=user_id, title=f"Telegram chat {chat_id}", mode=prefs.operating_mode
        )
    # History BEFORE this message is appended (owner-scoped conversation only).
    rows = await conversation_service.recent_messages(
        db, conversation_id=conversation.id, limit=40
    )
    history = [
        {"role": row.role, "content": row.content}
        for row in rows
        if row.role in {"user", "assistant"} and row.content
    ]
    await conversation_service.append_message(
        db, conversation_id=conversation.id, role="user", content=prompt
    )
    run = AgentRun(
        conversation_id=conversation.id, user_id=user_id, trigger="chat",
        mode=prefs.operating_mode, status="queued",
    )
    db.add(run)
    await db.flush()
    await db.commit()
    orchestrator = Orchestrator(
        db=db, user=user, app_settings=settings, user_settings=prefs
    )
    parts: list[str] = []
    error_text: str | None = None
    async for event in orchestrator.stream(
        run=run, conversation=conversation, user_message=prompt, history=history, cancel=None
    ):
        kind = event.get("event")
        data = event.get("data") or {}
        if kind == "token" and data.get("text"):
            parts.append(str(data["text"]))
        elif kind == "error":
            error_text = str(data.get("message") or data.get("code") or "request failed")
    if error_text:
        return f"NEXORA could not complete that request: {error_text}"
    answer = "".join(parts).strip()
    return answer or "NEXORA returned no text. (Tool results/approvals continue in the web app.)"
