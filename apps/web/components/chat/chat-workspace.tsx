"use client";

import { PanelLeft } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { VoiceControls } from "@/components/chat/voice-controls";
import { clampAudioLevel } from "@/lib/jarvis";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { API_URL, ApiRequestError, apiFetch } from "@/lib/api";
import { getCsrfToken, mutate } from "@/lib/client";
import {
  executeLocalAction,
  fetchBridgeContext,
  parseLocalCommand,
  probeLocalBridge,
} from "@/lib/local-bridge";
import type { VoiceState } from "@/lib/voice";
import type {
  ChatCitation,
  ChatMessageRecord,
  ConversationSummary,
  OperatingMode,
  ProposalRecord,
  UsageResponse,
} from "@/lib/types";

type DisplayMessage = ChatMessageRecord & { pending?: boolean };

type SseEvent = { event: string; data: Record<string, unknown> };

const SUGGESTIONS = [
  "What should I focus on today?",
  "Check the system health",
  "Show my preferences",
];

/** Voice level bars driven by ref (no re-render per analyser tick). */
function VoiceLevelBars({ levelRef }: { levelRef: { current: number } }) {
  const barRefs = useRef<Array<HTMLSpanElement | null>>([]);
  useEffect(() => {
    const thresholds = [0.3, 0.55, 0.8, 1];
    let raf = 0;
    const tick = () => {
      const level = clampAudioLevel(levelRef.current);
      barRefs.current.forEach((el, index) => {
        const threshold = thresholds[index] ?? 1;
        if (el) {
          el.style.backgroundColor =
            level >= threshold ? "var(--color-accent)" : "var(--color-elevated)";
        }
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [levelRef]);
  return (
    <span className="flex items-end gap-0.5" aria-hidden="true">
      {[0.3, 0.55, 0.8, 1].map((threshold, index) => (
        <span
          key={threshold}
          ref={(el) => {
            barRefs.current[index] = el;
          }}
          className="w-1 rounded-full bg-elevated"
          style={{ height: `${4 + index * 3}px` }}
        />
      ))}
    </span>
  );
}

function newId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `local-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function parseBlock(block: string): SseEvent | null {
  let event = "";
  const dataLines: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) {
      event = line.slice("event:".length).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice("data:".length).trimStart());
    }
  }
  if (!event) return null;
  try {
    const parsed: unknown = dataLines.length ? JSON.parse(dataLines.join("\n")) : {};
    return {
      event,
      data: parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : {},
    };
  } catch {
    return null;
  }
}

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function toDisplay(row: ChatMessageRecord): DisplayMessage {
  return { ...row, pending: false };
}

function relativeTime(value: string | null): string {
  if (!value) return "new";
  const then = new Date(value).getTime();
  const diff = Date.now() - then;
  const minutes = Math.round(diff / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return new Date(value).toLocaleDateString();
}

function citationTools(citations: ChatCitation[]): string[] {
  return Array.from(new Set(citations.map((item) => item.tool).filter((tool): tool is string => !!tool)));
}

export function ChatWorkspace({
  initialConversations,
  initialUsage,
  mode,
  autonomyPaused,
}: {
  initialConversations: ConversationSummary[];
  initialUsage: UsageResponse | null;
  mode: OperatingMode;
  autonomyPaused: boolean;
}) {
  const [conversations, setConversations] = useState<ConversationSummary[]>(initialConversations);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [proposals, setProposals] = useState<ProposalRecord[]>([]);
  const [usage, setUsage] = useState<UsageResponse | null>(initialUsage);
  const [draft, setDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [loadingThread, setLoadingThread] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [rejectingId, setRejectingId] = useState<string | null>(null);
  const [lastReply, setLastReply] = useState<string | null>(null);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [showSidebar, setShowSidebar] = useState(true);
  const voiceLevelRef = useRef(0);
  const [voiceInterrupt, setVoiceInterrupt] = useState(0);
  const [approveTarget, setApproveTarget] = useState<ProposalRecord | null>(null);
  const [password, setPassword] = useState("");
  const [approvalBusy, setApprovalBusy] = useState(false);
  const [approvalError, setApprovalError] = useState<string | null>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);
  const runIdRef = useRef<string | null>(null);

  const refreshConversations = useCallback(async () => {
    try {
      const rows = await apiFetch<ConversationSummary[]>("/api/v1/conversations?limit=50");
      setConversations(rows);
    } catch {
      // A failed refresh must not destroy the thread the owner is reading.
    }
  }, []);

  const refreshApprovals = useCallback(async () => {
    try {
      setProposals(await apiFetch<ProposalRecord[]>("/api/v1/approvals"));
    } catch {
      // Leave the previous panel in place on transient failures.
    }
  }, []);

  const refreshUsage = useCallback(async () => {
    try {
      setUsage(await apiFetch<UsageResponse>("/api/v1/ai/usage"));
    } catch {
      // Usage is informational; the chat remains usable.
    }
  }, []);

  useEffect(() => {
    void refreshApprovals();
  }, [refreshApprovals]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages, streaming]);

  async function loadConversation(id: string) {
    if (streaming) return;
    setActiveId(id);
    setError(null);
    setNotice(null);
    setWarnings([]);
    setLoadingThread(true);
    try {
      const rows = await apiFetch<ChatMessageRecord[]>(
        `/api/v1/conversations/${id}/messages?limit=200`,
      );
      setMessages(rows.map(toDisplay));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load this conversation.");
    } finally {
      setLoadingThread(false);
    }
  }

  function startNewConversation() {
    if (streaming) return;
    setActiveId(null);
    setMessages([]);
    setError(null);
    setNotice(null);
    setWarnings([]);
    setDraft("");
  }

  async function streamReply(text: string): Promise<void> {
    const assistantId = newId();
    const conversationAtStart = activeId;
    const now = new Date().toISOString();

    setMessages((prev) => [
      ...prev,
      {
        id: newId(),
        role: "user",
        content: text,
        citations: [],
        token_in: 0,
        token_out: 0,
        model_id: null,
        created_at: now,
        pending: false,
      },
      {
        id: assistantId,
        role: "assistant",
        content: "",
        citations: [],
        token_in: 0,
        token_out: 0,
        model_id: null,
        created_at: now,
        pending: true,
      },
    ]);
    setStreaming(true);
    setError(null);
    setNotice(null);
    setWarnings([]);
    runIdRef.current = null;

    try {
      // Sub-second desktop path: when the paired local agent is reachable,
      // safe PC commands execute on this machine immediately and speak a crisp
      // confirmation — no Vercel/Render/Neon round-trip. Phones and offline
      // agents fall through to the normal cloud stream unchanged.
      const localCommand = parseLocalCommand(text);
      if (localCommand) {
        const bridge = await probeLocalBridge(300);
        if (bridge?.ok) {
          const local = await executeLocalAction(localCommand.action);
          if (local.ok) {
            const reply = localCommand.confirmation;
            setMessages((prev) =>
              prev.map((message) =>
                message.id === assistantId
                  ? {
                      ...message,
                      content: reply,
                      pending: false,
                      model_id: "local-bridge",
                    }
                  : message,
              ),
            );
            setLastReply(reply);
            setNotice(
              `Executed locally on ${bridge.device} in ${local.ms}ms — no cloud round-trip.`,
            );
            return;
          }
          setNotice("Local PC bridge refused that action — using cloud routing.");
        }
      }

      // Foreground-window context ("this tab/app", "send it again", ...)
      // from the local bridge when available; null on phones/agent-off.
      const activeWindow = await fetchBridgeContext();

      const csrf = await getCsrfToken();
      const response = await fetch(`${API_URL}/api/v1/chat/stream`, {
        method: "POST",
        credentials: "include",
        cache: "no-store",
        headers: {
          Accept: "text/event-stream",
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf,
        },
        body: JSON.stringify({
          message: text,
          ...(conversationAtStart ? { conversation_id: conversationAtStart } : {}),
          ...(activeWindow ? { active_window: activeWindow } : {}),
        }),
      });

      if (!response.ok) {
        let message = "The assistant could not start a run.";
        try {
          const payload: unknown = await response.json();
          if (payload && typeof payload === "object") {
            const errorBody = (payload as { error?: { message?: unknown } }).error;
            const serverMessage = asString(errorBody?.message);
            if (serverMessage) message = serverMessage;
          }
        } catch {
          // Keep the generic message when the body is not an error envelope.
        }
        throw new Error(message);
      }
      if (!response.body) {
        throw new Error("The stream could not be opened.");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let conversationId = conversationAtStart;
      let finalStatus: string | null = null;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let boundary = buffer.indexOf("\n\n");
        while (boundary !== -1) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          boundary = buffer.indexOf("\n\n");

          const parsed = parseBlock(block);
          if (!parsed) continue;
          const { event, data } = parsed;

          if (event === "run_started") {
            const id = asString(data.conversation_id);
            if (id) {
              conversationId = id;
              setActiveId(id);
            }
            runIdRef.current = asString(data.run_id);
          } else if (event === "token") {
            const chunk = asString(data.text) ?? "";
            if (chunk) {
              setMessages((prev) =>
                prev.map((message) =>
                  message.id === assistantId
                    ? { ...message, content: message.content + chunk }
                    : message,
                ),
              );
            }
          } else if (event === "proposal") {
            setNotice("A mutating action is waiting for your approval.");
            await refreshApprovals();
          } else if (event === "step") {
            const code = asString(data.error_code);
            const denied = asString(data.status) === "denied";
            if (denied && code) {
              setWarnings((prev) => (prev.includes(code) ? prev : [...prev, code]));
            }
          } else if (event === "error") {
            setError(asString(data.message) ?? "The run failed.");
          } else if (event === "done") {
            finalStatus = asString(data.status);
            const serverWarnings = asStringArray(data.warnings);
            if (serverWarnings.length) setWarnings(serverWarnings);
            const id = asString(data.conversation_id);
            if (id) {
              conversationId = id;
              setActiveId(id);
            }
          }
        }
      }

      setMessages((prev) =>
        prev.map((message) =>
          message.id === assistantId ? { ...message, pending: false } : message,
        ),
      );
      await Promise.all([refreshConversations(), refreshApprovals(), refreshUsage()]);

      if (conversationId) {
        const rows = await apiFetch<ChatMessageRecord[]>(
          `/api/v1/conversations/${conversationId}/messages?limit=200`,
        );
        setMessages(rows.map(toDisplay));
        const lastAssistant = [...rows].reverse().find((row) => row.role === "assistant");
        setLastReply(lastAssistant?.content ?? null);
      }
      if (finalStatus === "awaiting_approval") {
        setNotice("The response is complete. Review the pending action to continue.");
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The request failed.");
      setMessages((prev) =>
        prev.map((message) =>
          message.id === assistantId && !message.content
            ? { ...message, content: "No response was received.", pending: false }
            : { ...message, pending: false },
        ),
      );
    } finally {
      setStreaming(false);
      runIdRef.current = null;
    }
  }

  async function send() {
    const text = draft.trim();
    if (!text || streaming) return;
    setVoiceInterrupt((token) => token + 1);
    setDraft("");
    await streamReply(text);
  }

  async function stopRun() {
    const runId = runIdRef.current;
    if (!runId) return;
    try {
      await mutate<{ status: string }>(`/api/v1/runs/${runId}/cancel`, { method: "POST" });
      setNotice("Stop requested. The run will end at the next safe boundary.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not stop the run.");
    }
  }

  async function rejectProposal(proposal: ProposalRecord) {
    setRejectingId(proposal.id);
    setError(null);
    try {
      await mutate<ProposalRecord>(`/api/v1/approvals/${proposal.id}/reject`, {
        method: "POST",
        json: { reason: "Rejected from chat" },
      });
      setNotice(`Rejected ${proposal.tool}.`);
      await refreshApprovals();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not reject the proposal.");
    } finally {
      setRejectingId(null);
    }
  }

  function openApproval(proposal: ProposalRecord) {
    setApproveTarget(proposal);
    setPassword("");
    setApprovalError(null);
  }

  async function confirmApproval() {
    if (!approveTarget || approvalBusy) return;
    setApprovalBusy(true);
    setApprovalError(null);
    try {
      const grant = await mutate<{ reauth_token: string }>("/api/v1/auth/reauth", {
        method: "POST",
        json: { password },
      });
      await mutate<ProposalRecord>(`/api/v1/approvals/${approveTarget.id}/approve`, {
        method: "POST",
        json: {},
        headers: { "X-Reauth-Token": grant.reauth_token },
      });
      setNotice(`Approved and executed ${approveTarget.tool}.`);
      setApproveTarget(null);
      setPassword("");
      await Promise.all([refreshApprovals(), refreshUsage(), refreshConversations()]);
    } catch (caught) {
      if (caught instanceof ApiRequestError) {
        setApprovalError(caught.message);
      } else {
        setApprovalError(caught instanceof Error ? caught.message : "Approval failed.");
      }
    } finally {
      setApprovalBusy(false);
    }
  }

  const activeConversation = conversations.find((item) => item.id === activeId) ?? null;
  const liveReplyText =
    [...messages].reverse().find((row) => row.role === "assistant" && row.pending)?.content ?? "";
  const today = usage?.today;
  const budgetPct =
    usage && usage.daily_budget_usd > 0
      ? Math.min(100, Math.round((usage.today.cost_usd / usage.daily_budget_usd) * 100))
      : 0;

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 overflow-y-auto p-4 sm:p-6 lg:overflow-hidden">
      <div className="flex shrink-0 flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Chat</h1>
          <p className="mt-1 text-sm text-muted">
            Ask, plan, and act. Mutating actions become proposals that need your approval.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {voiceState !== "idle" ? (
            <span className="flex items-center gap-1.5" title={`Voice: ${voiceState}`}>
              <VoiceLevelBars levelRef={voiceLevelRef} />
              <Badge
                tone={
                  voiceState === "listening"
                    ? "ok"
                    : voiceState === "thinking"
                      ? "warn"
                      : "neutral"
                }
              >
                {voiceState.toUpperCase()}
              </Badge>
            </span>
          ) : null}
          <Badge tone={autonomyPaused ? "warn" : "ok"}>
            {autonomyPaused ? "Autonomy paused" : `Mode: ${mode}`}
          </Badge>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setShowSidebar((value) => !value)}
            aria-expanded={showSidebar}
            aria-label="Toggle conversations sidebar"
          >
            <PanelLeft size={15} aria-hidden="true" className="mr-1.5" />
            Conversations
          </Button>
          <Button variant="secondary" size="sm" onClick={startNewConversation} disabled={streaming}>
            New chat
          </Button>
        </div>
      </div>

      <div
        className={`grid min-h-0 flex-1 gap-4 ${
          showSidebar
            ? "lg:grid-cols-[240px_minmax(0,1fr)_300px]"
            : "lg:grid-cols-[minmax(0,1fr)_300px]"
        }`}
      >
        <aside
          className={`card max-h-64 min-h-0 flex-col overflow-hidden lg:max-h-none ${
            showSidebar ? "flex" : "hidden"
          }`}
        >
          <div className="border-b border-line px-4 py-3">
            <h2 className="text-sm font-semibold">Conversations</h2>
            <p className="mt-0.5 text-xs text-muted">{conversations.length} active</p>
          </div>
          <ul className="flex-1 overflow-y-auto p-2">
            {conversations.length === 0 ? (
              <li className="px-2 py-6 text-center text-xs text-muted">
                No conversations yet. Start one on the right.
              </li>
            ) : (
              conversations.map((conversation) => {
                const active = conversation.id === activeId;
                return (
                  <li key={conversation.id}>
                    <button
                      type="button"
                      onClick={() => void loadConversation(conversation.id)}
                      disabled={streaming}
                      className={`w-full rounded-lg px-3 py-2 text-left transition-colors ${
                        active ? "bg-accent-soft text-accent" : "hover:bg-elevated"
                      } disabled:opacity-60`}
                      aria-current={active ? "true" : undefined}
                    >
                      <span className="block truncate text-sm font-medium">{conversation.title}</span>
                      <span className="mt-0.5 block text-[11px] text-muted">
                        {relativeTime(conversation.last_message_at)} · {conversation.token_count} tokens
                      </span>
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </aside>

        <section className="card flex min-h-[440px] min-w-0 flex-1 flex-col overflow-hidden lg:min-h-0">
          <header className="flex items-center justify-between border-b border-line px-4 py-3">
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold">
                {activeConversation?.title ?? "New conversation"}
              </h2>
              <p className="mt-0.5 text-xs text-muted">
                {activeConversation
                  ? `${activeConversation.token_count} tokens · $${activeConversation.cost_usd.toFixed(4)}`
                  : "The first message creates the conversation."}
              </p>
            </div>
            {streaming ? (
              <Button variant="ghost" size="sm" onClick={() => void stopRun()}>
                Stop
              </Button>
            ) : null}
          </header>

          <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4" aria-live="polite">
            <div className="mx-auto w-full max-w-3xl space-y-4">
            {loadingThread ? <p className="text-sm text-muted">Loading…</p> : null}

            {!loadingThread && messages.length === 0 ? (
              <div className="mx-auto max-w-md py-10 text-center">
                <p className="text-sm font-medium">What do you want NEXORA to do?</p>
                <p className="mt-1 text-xs text-muted">
                  Read-only tools run immediately. Changes become approval proposals.
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  {SUGGESTIONS.map((suggestion) => (
                    <button
                      key={suggestion}
                      type="button"
                      onClick={() => setDraft(suggestion)}
                      className="rounded-full border border-line px-3 py-1.5 text-xs text-muted transition-colors hover:bg-elevated hover:text-ink"
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            {messages.map((message) => {
              const isUser = message.role === "user";
              const tools = citationTools(message.citations);
              return (
                <article
                  key={message.id}
                  className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}
                >
                  <div
                    className={`max-w-[92%] rounded-2xl px-4 py-3 text-sm ${
                      isUser
                        ? "bg-accent text-white"
                        : "border border-line bg-elevated text-ink"
                    }`}
                  >
                    <p className="whitespace-pre-wrap break-words">
                      {message.content}
                      {message.pending ? <span className="ml-1 animate-pulse">▍</span> : null}
                    </p>
                    {!isUser && tools.length > 0 ? (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {tools.map((tool) => (
                          <span
                            key={tool}
                            className="rounded-full bg-surface px-2 py-0.5 font-mono text-[10px] text-muted"
                          >
                            {tool}
                          </span>
                        ))}
                      </div>
                    ) : null}
                  </div>
                  {!isUser && (message.model_id || message.token_out > 0) ? (
                    <p className="mt-1 px-1 text-[11px] text-muted">
                      {message.model_id ?? "deterministic"} · {message.token_out} output tokens
                    </p>
                  ) : null}
                </article>
              );
            })}
            <div ref={bottomRef} />
            </div>
          </div>

          <div className="shrink-0 border-t border-line p-3">
            <div className="mx-auto w-full max-w-3xl">
            {error ? (
              <p className="mb-2 rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">
                {error}
              </p>
            ) : null}
            {notice ? (
              <p className="mb-2 rounded-lg bg-ok-soft px-3 py-2 text-xs text-ok" role="status">
                {notice}
              </p>
            ) : null}
            {warnings.length > 0 ? (
              <p className="mb-2 text-[11px] text-warn">Notices: {warnings.join(", ")}</p>
            ) : null}
            <label htmlFor="chat-input" className="sr-only">
              Message
            </label>
            <textarea
              id="chat-input"
              className="input min-h-20 resize-y"
              placeholder="Ask NEXORA… (Enter to send, Shift+Enter for a new line)"
              value={draft}
              maxLength={8000}
              onChange={(event) => {
                setDraft(event.target.value);
                // Speaking a reply and typing must never overlap.
                setVoiceInterrupt((token) => token + 1);
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send();
                }
              }}
              disabled={streaming}
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] text-muted">{draft.length}/8000</span>
              <VoiceControls
                onTranscript={(text) => setDraft(text)}
                onWakeCommand={(text) => {
                  setDraft("");
                  void streamReply(text);
                }}
                onVoiceSend={(text) => {
                  setDraft("");
                  void streamReply(text);
                }}
                onStop={() => {
                  if (streaming) void stopRun();
                }}
                onAudioLevel={(level) => {
                  voiceLevelRef.current = clampAudioLevel(level);
                }}
                onVoiceState={setVoiceState}
                interruptToken={voiceInterrupt}
                lastReply={lastReply}
                liveReplyText={liveReplyText}
                streaming={streaming}
                disabled={streaming}
              />
              <Button onClick={() => void send()} disabled={streaming || !draft.trim()}>
                {streaming ? "Working…" : "Send"}
              </Button>
            </div>
          </div>
            </div>
        </section>

        <aside className="min-h-0 space-y-4 lg:overflow-y-auto lg:pr-1">
          <section className="card">
            <header className="border-b border-line px-4 py-3">
              <h2 className="text-sm font-semibold">Usage today</h2>
              <p className="mt-0.5 text-xs text-muted">
                {today ? `${today.calls} model calls` : "No calls yet"}
              </p>
            </header>
            <div className="space-y-3 px-4 py-4 text-sm">
              <div className="flex items-center justify-between">
                <span className="text-muted">Tokens</span>
                <span className="tabular-nums font-medium">
                  {today ? (today.prompt_tokens + today.completion_tokens).toLocaleString() : 0}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted">Cost</span>
                <span className="tabular-nums font-medium">
                  ${today ? today.cost_usd.toFixed(4) : "0.0000"}
                </span>
              </div>
              <div>
                <div className="flex items-center justify-between text-xs text-muted">
                  <span>Daily budget</span>
                  <span className="tabular-nums">
                    ${usage ? usage.daily_budget_usd.toFixed(2) : "0.00"}
                  </span>
                </div>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-elevated">
                  <div
                    className="h-full rounded-full bg-accent"
                    style={{ width: `${budgetPct}%` }}
                    aria-hidden="true"
                  />
                </div>
              </div>
              <p className="text-[11px] text-muted">
                Per-run cap ${usage ? usage.run_budget_usd.toFixed(2) : "0.00"}
              </p>
            </div>
          </section>

          <section className="card">
            <header className="flex items-center justify-between border-b border-line px-4 py-3">
              <div>
                <h2 className="text-sm font-semibold">Pending approvals</h2>
                <p className="mt-0.5 text-xs text-muted">Nothing runs until you approve.</p>
              </div>
              <Badge tone={proposals.length > 0 ? "warn" : "neutral"}>{proposals.length}</Badge>
            </header>
            <div className="space-y-3 px-4 py-4">
              {proposals.length === 0 ? (
                <p className="text-xs text-muted">No actions are waiting.</p>
              ) : (
                proposals.map((proposal) => (
                  <article key={proposal.id} className="rounded-lg border border-line p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-[11px]" title={proposal.tool}>
                        {proposal.tool}
                      </span>
                      <Badge
                        tone={
                          proposal.risk === "critical"
                            ? "danger"
                            : proposal.risk === "high"
                              ? "warn"
                              : "neutral"
                        }
                      >
                        {proposal.risk}
                      </Badge>
                    </div>
                    <pre className="mt-2 max-h-32 overflow-auto whitespace-pre-wrap break-words text-[10px] text-muted">
                      {proposal.preview_md}
                    </pre>
                    <p className="mt-1 text-[10px] text-muted">
                      Expires {new Date(proposal.expires_at).toLocaleString()}
                    </p>
                    <div className="mt-2 flex gap-2">
                      <Button size="sm" onClick={() => openApproval(proposal)}>
                        Approve…
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void rejectProposal(proposal)}
                        disabled={rejectingId === proposal.id}
                      >
                        {rejectingId === proposal.id ? "Rejecting…" : "Reject"}
                      </Button>
                    </div>
                  </article>
                ))
              )}
            </div>
          </section>
        </aside>
      </div>

      {approveTarget ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="approval-title"
        >
          <form
            className="card w-full max-w-md p-5"
            onSubmit={(event) => {
              event.preventDefault();
              void confirmApproval();
            }}
          >
            <h2 id="approval-title" className="text-base font-semibold">
              Confirm with your password
            </h2>
            <p className="mt-1 text-xs text-muted">
              You are about to approve{" "}
              <code className="rounded bg-elevated px-1 py-0.5 font-mono text-[11px]">
                {approveTarget.tool}
              </code>
              . This grant is single-use.
            </p>
            <pre className="mt-3 max-h-40 overflow-auto rounded-lg bg-elevated p-3 text-[11px] text-muted">
              {approveTarget.preview_md}
            </pre>
            <label htmlFor="approval-password" className="label mt-4">
              Password
            </label>
            <input
              id="approval-password"
              type="password"
              className="input"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
              disabled={approvalBusy}
            />
            {approvalError ? (
              <p className="mt-2 text-xs text-danger" role="alert">
                {approvalError}
              </p>
            ) : null}
            <div className="mt-4 flex justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                onClick={() => setApproveTarget(null)}
                disabled={approvalBusy}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={approvalBusy || !password}>
                {approvalBusy ? "Approving…" : "Approve and run"}
              </Button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
