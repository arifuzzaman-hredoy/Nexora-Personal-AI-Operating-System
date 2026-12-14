"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { VoiceControls } from "@/components/chat/voice-controls";
import { SoulCard, TodayTabsCard } from "@/components/jarvis/jarvis-briefing";
import { JarvisHudCanvas } from "@/components/jarvis/jarvis-hud-canvas";
import { ProactiveCare } from "@/components/jarvis/proactive-care";
import { VisionControls } from "@/components/jarvis/vision-controls";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { API_URL, ApiRequestError, apiFetch } from "@/lib/api";
import { getCsrfToken, mutate } from "@/lib/client";
import {
  executeLocalAction,
  parseLocalCommand,
  probeLocalBridge,
} from "@/lib/local-bridge";
import {
  JARVIS_CONTEXT_MODES,
  JARVIS_NODE_ORDER,
  JARVIS_TABS,
  appendJarvisLog,
  clampAudioLevel,
  contextModeLabel,
  contextModeOpenLabel,
  contextModeTarget,
  createJarvisLogEntry,
  filterJarvisLogs,
  formatClock,
  hudStatusLabel,
  initialJarvisNodes,
  logKindLabel,
  nodeStatusLabel,
  nodeTone,
  summarizeComputerNode,
  summarizeMemoryNode,
  summarizePatternNode,
  summarizeSkillsNode,
  summarizeSseEvent,
  type JarvisContextMode,
  type JarvisConversationMode,
  type JarvisLogEntry,
  type JarvisNode,
  type JarvisNodeKey,
  type JarvisTab,
  type JarvisVisualMode,
} from "@/lib/jarvis";
import type { VoiceState } from "@/lib/voice";
import { voiceStateLabel } from "@/lib/voice";
import type {
  ChatCitation,
  ChatMessageRecord,
  OperatingMode,
  ProposalRecord,
} from "@/lib/types";

type DisplayMessage = ChatMessageRecord & { pending?: boolean };
type SseEvent = { event: string; data: Record<string, unknown> };

function newId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `local-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function parseBlock(block: string): SseEvent | null {
  let event = "";
  const dataLines: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) event = line.slice("event:".length).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice("data:".length).trimStart());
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

function citationTools(citations: ChatCitation[]): string[] {
  return Array.from(new Set(citations.map((item) => item.tool).filter((tool): tool is string => !!tool)));
}

function proposalTone(risk: string): "danger" | "warn" | "neutral" {
  if (risk === "critical") return "danger";
  if (risk === "high") return "warn";
  return "neutral";
}

/** Percent readout driven straight from the level ref (no re-renders). */
function HudLevelPercent({ levelRef }: { levelRef: { current: number } }) {
  const spanRef = useRef<HTMLSpanElement | null>(null);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      if (spanRef.current) {
        spanRef.current.textContent = `${Math.round(clampAudioLevel(levelRef.current) * 100)}%`;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [levelRef]);
  return (
    <span ref={spanRef} className="font-mono text-[10px] text-muted">
      {Math.round(clampAudioLevel(levelRef.current) * 100)}%
    </span>
  );
}

export function JarvisHud({
  mode,
  initialAutonomyPaused,
}: {
  mode: OperatingMode;
  initialAutonomyPaused: boolean;
}) {
  const [nodes, setNodes] = useState<Record<JarvisNodeKey, JarvisNode>>(() =>
    initialJarvisNodes(),
  );
  const [selectedNode, setSelectedNode] = useState<JarvisNodeKey>("memory");
  const [activeTab, setActiveTab] = useState<JarvisTab>("audio");
  const [conversationMode, setConversationMode] = useState<JarvisConversationMode>("voice");
  const [contextMode, setContextMode] = useState<JarvisContextMode>("web");
  const [visualMode, setVisualMode] = useState<JarvisVisualMode>("orb");
  const [autonomyPaused, setAutonomyPaused] = useState(initialAutonomyPaused);
  const [terminated, setTerminated] = useState(initialAutonomyPaused);
  const [terminateBusy, setTerminateBusy] = useState(false);
  const [terminateError, setTerminateError] = useState<string | null>(null);

  const [logEntries, setLogEntries] = useState<JarvisLogEntry[]>([]);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  // Audio level lives in a ref, NOT state: the analyser fires per frame and
  // setState here re-rendered the entire HUD tree (canvas, logs, cards) at
  // display rate. The canvas and the % readout below read this ref directly.
  const voiceLevelRef = useRef(0);
  const [liveTranscript, setLiveTranscript] = useState("");
  const [interruptToken, setInterruptToken] = useState(0);
  const [stopSignal, setStopSignal] = useState(0);

  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [proposals, setProposals] = useState<ProposalRecord[]>([]);
  const [draft, setDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [lastReply, setLastReply] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [rejectingId, setRejectingId] = useState<string | null>(null);
  const [approveTarget, setApproveTarget] = useState<ProposalRecord | null>(null);
  const [password, setPassword] = useState("");
  const [approvalBusy, setApprovalBusy] = useState(false);
  const [approvalError, setApprovalError] = useState<string | null>(null);

  const initializedRef = useRef(false);
  const conversationIdRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const runIdRef = useRef<string | null>(null);
  const streamingRef = useRef(false);
  const terminatedRef = useRef(initialAutonomyPaused);
  const voiceStateRef = useRef<VoiceState>("idle");
  const messageEndRef = useRef<HTMLDivElement | null>(null);
  const messagesScrollRef = useRef<HTMLDivElement | null>(null);
  const logListRef = useRef<HTMLOListElement | null>(null);

  const appendLog = useCallback(
    (kind: JarvisLogEntry["kind"], message: string, detail?: string | null) => {
      setLogEntries((prev) =>
        appendJarvisLog(prev, createJarvisLogEntry(kind, message, Date.now(), detail)),
      );
    },
    [],
  );

  const refreshNodes = useCallback(async () => {
    const [memory, readiness, tools, computer, workflows] = await Promise.allSettled([
      apiFetch<unknown>("/api/v1/memory/stats"),
      apiFetch<unknown>("/api/v1/system/readiness"),
      apiFetch<unknown>("/api/v1/ai-automation/tools"),
      apiFetch<unknown>("/api/v1/computer/status"),
      apiFetch<unknown>("/api/v1/workflows/executions?limit=20"),
    ]);
    const value = (result: PromiseSettledResult<unknown>): unknown =>
      result.status === "fulfilled" ? result.value : null;
    setNodes({
      memory: summarizeMemoryNode(value(memory)),
      skills: summarizeSkillsNode(value(tools), value(readiness)),
      pc: summarizeComputerNode(value(computer)),
      pattern: summarizePatternNode(value(workflows)),
    });
  }, []);

  const refreshApprovals = useCallback(async () => {
    try {
      setProposals(await apiFetch<ProposalRecord[]>("/api/v1/approvals"));
    } catch {
      // Keep the previous approval cards on a transient failure.
    }
  }, []);

  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;
    appendLog("system", "JARVIS HUD online. Voice pipeline armed.");
    void refreshNodes();
    void refreshApprovals();
  }, [appendLog, refreshApprovals, refreshNodes]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void refreshNodes();
    }, 30_000);
    return () => window.clearInterval(timer);
  }, [refreshNodes]);

  useEffect(() => {
    // Scroll only the message pane itself — never ancestors (page jump on mobile).
    if (messagesScrollRef.current) {
      messagesScrollRef.current.scrollTop = messagesScrollRef.current.scrollHeight;
    }
  }, [messages, streaming, conversationMode]);

  useEffect(() => {
    if (logListRef.current) {
      logListRef.current.scrollTop = logListRef.current.scrollHeight;
    }
  }, [logEntries.length, activeTab]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  function handleVoiceState(state: VoiceState): void {
    if (voiceStateRef.current === state) return;
    voiceStateRef.current = state;
    setVoiceState(state);
    appendLog("audio", `Voice state -> ${voiceStateLabel(state)}`);
  }

  function handleLiveTranscript(text: string): void {
    setLiveTranscript(text);
  }

  function handleTranscript(text: string): void {
    setDraft(text);
    setLiveTranscript(text);
    appendLog("voice", text);
  }

  function handleAudioLevel(level: number): void {
    voiceLevelRef.current = clampAudioLevel(level);
  }

  async function streamReply(raw: string, source: "voice" | "agent" | "prompt"): Promise<void> {
    const text = raw.trim();
    if (!text || streamingRef.current || terminatedRef.current) return;
    setStreaming(true);
    streamingRef.current = true;
    setError(null);
    setNotice(null);
    setWarnings([]);
    setDraft("");
    runIdRef.current = null;

    const assistantId = newId();
    const now = new Date().toISOString();
    const conversationAtStart = conversationIdRef.current;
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
    appendLog(
      source === "voice" ? "audio" : "system",
      source === "voice" ? "VOICE turn sent to orchestrator" : `Agent prompt sent: ${text}`,
    );

    const controller = new AbortController();
    abortRef.current = controller;
    let aborted = false;
    let streamedText = "";
    let activeConversationId = conversationAtStart;

    try {
      // Desktop fast lane: the paired agent executes safe PC commands on this
      // machine in milliseconds. The crisp confirmation lands as a normal
      // assistant reply so the voice loop speaks it and resumes listening.
      const localCommand = parseLocalCommand(text);
      if (localCommand) {
        const bridge = await probeLocalBridge(300);
        if (bridge?.ok) {
          const local = await executeLocalAction(localCommand.action);
          if (local.ok) {
            setMessages((prev) =>
              prev.map((message) =>
                message.id === assistantId
                  ? {
                      ...message,
                      content: localCommand.confirmation,
                      pending: false,
                      model_id: "local-bridge",
                    }
                  : message,
              ),
            );
            setLastReply(localCommand.confirmation);
            setNotice(
              `Executed locally on ${bridge.device} in ${local.ms}ms — no cloud round-trip.`,
            );
            appendLog(
              "system",
              `LOCAL BRIDGE: ${localCommand.label} (${local.ms}ms)`,
            );
            return;
          }
          setNotice("Local PC bridge refused that action — using cloud routing.");
        }
      }

      const csrf = await getCsrfToken();
      const response = await fetch(`${API_URL}/api/v1/chat/stream`, {
        method: "POST",
        credentials: "include",
        cache: "no-store",
        signal: controller.signal,
        headers: {
          Accept: "text/event-stream",
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf,
        },
        body: JSON.stringify({
          message: text,
          ...(conversationAtStart ? { conversation_id: conversationAtStart } : {}),
        }),
      });

      if (!response.ok) {
        let message = "The assistant could not start a run.";
        try {
          const payload: unknown = await response.json();
          if (payload && typeof payload === "object") {
            const body = (payload as { error?: { message?: unknown } }).error;
            const serverMessage = asString(body?.message);
            if (serverMessage) message = serverMessage;
          }
        } catch {
          // Keep the generic message for unexpected error envelopes.
        }
        throw new Error(message);
      }
      if (!response.body) throw new Error("The stream could not be opened.");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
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
              activeConversationId = id;
              conversationIdRef.current = id;
            }
            runIdRef.current = asString(data.run_id);
          } else if (event === "token") {
            const chunk = asString(data.text) ?? "";
            if (chunk) {
              streamedText += chunk;
              setMessages((prev) =>
                prev.map((message) =>
                  message.id === assistantId
                    ? { ...message, content: message.content + chunk }
                    : message,
                ),
              );
            }
          } else if (event === "proposal") {
            await refreshApprovals();
          } else if (event === "step") {
            const code = asString(data.error_code);
            const denied = asString(data.status) === "denied";
            if (denied && code) {
              setWarnings((prev) => (prev.includes(code) ? prev : [...prev, code]));
            }
          } else if (event === "done") {
            finalStatus = asString(data.status);
            const serverWarnings = asStringArray(data.warnings);
            if (serverWarnings.length) setWarnings(serverWarnings);
            const id = asString(data.conversation_id);
            if (id) {
              activeConversationId = id;
              conversationIdRef.current = id;
            }
          } else if (event === "error") {
            setError(asString(data.message) ?? "The run failed.");
          }

          const summary = summarizeSseEvent(event, data);
          if (summary) appendLog(summary.kind, summary.message, summary.detail);
        }
      }

      setMessages((prev) =>
        prev.map((message) =>
          message.id === assistantId ? { ...message, pending: false } : message,
        ),
      );
      await refreshApprovals();
      void refreshNodes();

      if (activeConversationId) {
        try {
          const rows = await apiFetch<ChatMessageRecord[]>(
            `/api/v1/conversations/${activeConversationId}/messages?limit=200`,
          );
          setMessages(rows.map((row) => ({ ...row, pending: false })));
          const lastAssistant = [...rows].reverse().find((row) => row.role === "assistant");
          setLastReply(lastAssistant?.content ?? null);
        } catch {
          // Keep the streamed text if the thread refresh fails.
          if (streamedText.trim()) setLastReply(streamedText.trim());
        }
      } else if (streamedText.trim()) {
        setLastReply(streamedText.trim());
      }

      if (finalStatus === "awaiting_approval") {
        setNotice("A mutating action is waiting for approval. Review the AGENT panel.");
      }
    } catch (caught) {
      aborted =
        controller.signal.aborted ||
        (caught instanceof Error && caught.name === "AbortError");
      if (aborted) {
        appendLog(
          "system",
          terminatedRef.current
            ? "TERMINATE aborted the active stream."
            : "STOP aborted the active stream.",
        );
      } else {
        const message = caught instanceof Error ? caught.message : "The request failed.";
        setError(message);
        appendLog("error", message);
      }
      setMessages((prev) =>
        prev.map((message) =>
          message.id === assistantId && !message.content
            ? {
                ...message,
                content: aborted ? "Stopped." : "No response was received.",
                pending: false,
              }
            : { ...message, pending: false },
        ),
      );
    } finally {
      streamingRef.current = false;
      setStreaming(false);
      if (abortRef.current === controller) abortRef.current = null;
      runIdRef.current = null;
    }
  }

  function sendPrompt(): void {
    const text = draft.trim();
    if (!text || streamingRef.current || terminatedRef.current) return;
    setInterruptToken((token) => token + 1);
    void streamReply(text, "prompt");
  }

  function stopFromVoice(): void {
    abortRef.current?.abort();
    appendLog("system", "STOP pressed from the voice bar.");
  }

  function changeContextMode(next: JarvisContextMode): void {
    setContextMode(next);
    appendLog("system", `Context mode -> ${contextModeLabel(next)}`);
  }

  function changeVisualMode(next: JarvisVisualMode): void {
    setVisualMode(next);
    appendLog("system", `Visual mode -> ${next.toUpperCase()}`);
  }

  async function terminateAll(): Promise<void> {
    if (terminated || terminateBusy) return;
    setTerminateError(null);
    setTerminateBusy(true);
    setTerminated(true);
    terminatedRef.current = true;
    setStopSignal((token) => token + 1);
    setInterruptToken((token) => token + 1);
    setVoiceState("idle");
    voiceStateRef.current = "idle";
    voiceLevelRef.current = 0;
    setLiveTranscript("");
    abortRef.current?.abort();
    appendLog("system", "TERMINATE engaged: voice and streaming stopped.");

    const runId = runIdRef.current;
    if (runId) {
      void mutate<unknown>(`/api/v1/runs/${runId}/cancel`, {
        method: "POST",
        json: {},
      }).catch(() => undefined);
    }

    try {
      await mutate<unknown>("/api/v1/computer/emergency-stop", {
        method: "POST",
        json: {},
      });
      setAutonomyPaused(true);
      setNotice("TERMINATE complete. Autonomy is paused and active workflows were cancelled.");
      appendLog("system", "Emergency stop accepted. Autonomy paused.");
    } catch (caught) {
      try {
        await mutate<unknown>("/api/v1/settings/autonomy/pause", {
          method: "POST",
          json: {},
        });
        setAutonomyPaused(true);
        setNotice("Autonomy is paused. Emergency stop reported a warning; voice is still stopped.");
        appendLog("system", "Autonomy paused through the settings fallback.");
      } catch (fallback) {
        const first = caught instanceof Error ? caught.message : "Emergency stop failed.";
        const second = fallback instanceof Error ? fallback.message : "Pause fallback failed.";
        setTerminateError(`${first} ${second}`);
        appendLog("error", "TERMINATE could not reach the backend.", `${first} · ${second}`);
      }
    } finally {
      setTerminateBusy(false);
      void refreshNodes();
    }
  }

  async function rejectProposal(proposal: ProposalRecord): Promise<void> {
    setRejectingId(proposal.id);
    setError(null);
    try {
      await mutate<ProposalRecord>(`/api/v1/approvals/${proposal.id}/reject`, {
        method: "POST",
        json: { reason: "Rejected from Jarvis HUD" },
      });
      setNotice(`Rejected ${proposal.tool}.`);
      appendLog("approval", `Rejected ${proposal.tool}`, `L${proposal.level}`);
      await refreshApprovals();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not reject the proposal.");
    } finally {
      setRejectingId(null);
    }
  }

  function openApproval(proposal: ProposalRecord): void {
    setApproveTarget(proposal);
    setPassword("");
    setApprovalError(null);
  }

  async function confirmApproval(): Promise<void> {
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
      appendLog(
        "approval",
        `Approved ${approveTarget.tool}`,
        `L${approveTarget.level} · single-use grant`,
      );
      setNotice(`Approved and executed ${approveTarget.tool}.`);
      setApproveTarget(null);
      setPassword("");
      await Promise.all([refreshApprovals(), refreshNodes()]);
    } catch (caught) {
      if (caught instanceof ApiRequestError) setApprovalError(caught.message);
      else setApprovalError(caught instanceof Error ? caught.message : "Approval failed.");
    } finally {
      setApprovalBusy(false);
    }
  }

  const visibleLogs = filterJarvisLogs(logEntries, activeTab);
  const liveReplyText =
    [...messages].reverse().find((row) => row.role === "assistant" && row.pending)?.content ?? "";
  const selected = nodes[selectedNode];
  const status = hudStatusLabel(terminated, autonomyPaused);
  const contextTarget = contextModeTarget(contextMode);
  const contextOpen = contextModeOpenLabel(contextMode);
  const contextHint =
    JARVIS_CONTEXT_MODES.find((item) => item.id === contextMode)?.hint ?? "";

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 overflow-y-auto p-4 sm:p-6 lg:overflow-hidden">
      <header className="flex shrink-0 flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Jarvis HUD</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            Audio-reactive command deck for the real-time Bangla/English voice pipeline. Voice
            turns use the same orchestrator, permissions, and L0–L5 approvals as typed chat.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={terminated || autonomyPaused ? "warn" : "ok"}>{status}</Badge>
          <Badge tone="neutral">Mode: {mode}</Badge>
          <Badge tone={proposals.length > 0 ? "warn" : "neutral"}>
            {proposals.length} approval{proposals.length === 1 ? "" : "s"}
          </Badge>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-4 lg:min-h-0 lg:flex-1 lg:grid-cols-[280px_minmax(0,1fr)] lg:overflow-hidden xl:grid-cols-[300px_minmax(0,1fr)_340px]">
        <aside className="order-3 space-y-4 lg:order-1 lg:min-h-0 lg:overflow-y-auto lg:pr-1">
          <section className="card overflow-hidden">
            <header className="flex items-center justify-between border-b border-line px-3 py-2.5">
              <div>
                <h2 className="font-mono text-[11px] tracking-[0.2em] text-accent">MODULE NODES</h2>
                <p className="mt-0.5 text-[11px] text-muted">Live status · 30s sync</p>
              </div>
              <span className="h-2 w-2 animate-pulse rounded-full bg-ok" aria-hidden="true" />
            </header>
            <div className="grid grid-cols-2 gap-2 p-3">
              {JARVIS_NODE_ORDER.map((key) => {
                const node = nodes[key];
                const active = key === selectedNode;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setSelectedNode(key)}
                    aria-pressed={active}
                    className={`rounded-lg border p-2.5 text-left transition-colors ${
                      active
                        ? "border-accent/60 bg-accent-soft"
                        : "border-line bg-surface hover:bg-elevated"
                    }`}
                  >
                    <span className="flex items-center justify-between gap-1">
                      <span className="font-mono text-[10px] font-semibold tracking-[0.16em]">
                        {node.label}
                      </span>
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          node.status === "online"
                            ? "bg-ok"
                            : node.status === "degraded"
                              ? "bg-warn"
                              : "bg-danger"
                        }`}
                        aria-hidden="true"
                      />
                    </span>
                    <span className="mt-2 block truncate text-sm font-medium">{node.metric}</span>
                    <span className="mt-0.5 block truncate text-[10px] text-muted">
                      {nodeStatusLabel(node.status)}
                    </span>
                  </button>
                );
              })}
            </div>
            <p className="border-t border-line px-3 py-2 text-[11px] text-muted">
              {selected.detail}
            </p>
          </section>

          <ProactiveCare />

          <section className="card flex min-h-[320px] flex-col overflow-hidden">
            <div className="flex flex-wrap gap-1 border-b border-line p-2" role="tablist" aria-label="Jarvis logs">
              {JARVIS_TABS.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`rounded-md px-2 py-1 font-mono text-[9px] tracking-[0.12em] transition-colors ${
                    activeTab === tab.id
                      ? "bg-accent text-white"
                      : "text-muted hover:bg-elevated hover:text-ink"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            <ol
              ref={logListRef}
              className="max-h-[360px] flex-1 space-y-1 overflow-y-auto p-2 font-mono text-[10px] leading-relaxed"
            >
              {visibleLogs.length === 0 ? (
                <li className="px-1 py-4 text-center font-sans text-[11px] text-muted">
                  No {activeTab === "detailed" ? "telemetry" : activeTab} entries yet.
                </li>
              ) : (
                visibleLogs.map((entry) => (
                  <li key={entry.id} className="flex gap-2">
                    <time className="shrink-0 text-muted">{formatClock(entry.at)}</time>
                    <span
                      className={`w-14 shrink-0 uppercase ${
                        entry.kind === "error"
                          ? "text-danger"
                          : entry.kind === "voice"
                            ? "text-accent"
                            : "text-muted"
                      }`}
                    >
                      {logKindLabel(entry.kind)}
                    </span>
                    <span className="min-w-0 break-words text-ink">
                      {entry.message}
                      {entry.detail ? <span className="text-muted"> :: {entry.detail}</span> : null}
                    </span>
                  </li>
                ))
              )}
              <li />
            </ol>
          </section>
        </aside>

        <div className="order-1 flex flex-col gap-4 lg:order-2 lg:min-h-0">
          <JarvisHudCanvas
            audioLevelRef={voiceLevelRef}
            voiceState={voiceState}
            visualMode={visualMode}
            onVisualModeChange={changeVisualMode}
            autonomyPaused={autonomyPaused}
            terminated={terminated}
            terminateBusy={terminateBusy}
            onTerminate={() => void terminateAll()}
          />
          {terminateError ? (
            <p className="shrink-0 rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">
              {terminateError}
            </p>
          ) : null}

          <section className="card flex min-h-[480px] flex-col overflow-hidden lg:min-h-0 lg:flex-1">
          <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2.5">
            <div className="flex rounded-lg border border-line p-0.5" role="group" aria-label="Conversation mode">
              {(["voice", "agent"] as const).map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => {
                    setConversationMode(item);
                    appendLog("system", `Conversation mode -> ${item.toUpperCase()}`);
                  }}
                  aria-pressed={conversationMode === item}
                  className={`rounded-md px-3 py-1 font-mono text-[10px] tracking-[0.18em] transition-colors ${
                    conversationMode === item
                      ? "bg-accent text-white"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  {item === "voice" ? "VOICE" : "AGENT"}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <Badge
                tone={
                  voiceState === "listening"
                    ? "ok"
                    : voiceState === "thinking"
                      ? "warn"
                      : "neutral"
                }
              >
                {voiceStateLabel(voiceState)}
              </Badge>
              <HudLevelPercent levelRef={voiceLevelRef} />
            </div>
          </header>

          <div ref={messagesScrollRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3" aria-live="polite">
            {conversationMode === "voice" ? (
              <>
                <div className="rounded-xl border border-accent/30 bg-accent-soft/60 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[10px] tracking-[0.2em] text-accent">
                      LIVE TRANSCRIPT
                    </span>
                    <span className="font-mono text-[9px] tracking-[0.16em] text-muted">
                      BN + EN
                    </span>
                  </div>
                  <p className="mt-3 min-h-12 text-lg font-medium leading-snug">
                    {liveTranscript ||
                      (voiceState === "listening"
                        ? "Listening… speak now."
                        : voiceState === "thinking"
                          ? "Thinking…"
                          : terminated
                            ? "Voice is terminated. Reload after resuming autonomy to re-arm."
                            : "Start VOICE / AGENT mode or use the microphone button below.")}
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                    <span className="rounded-full border border-line bg-surface px-2 py-0.5">
                      {terminated ? "VOICE LOCKED" : "HANDS-FREE READY"}
                    </span>
                    <span>{streaming ? "Streaming reply." : "Approvals stay L0–L5."}</span>
                  </div>
                </div>

                {messages.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-line p-4 text-sm text-muted">
                    Ask about today, memory, skills, your PC, or patterns. Voice replies are
                    spoken with the free Edge neural voices configured in Step 2.
                  </div>
                ) : (
                  messages.slice(-6).map((message) => (
                    <article key={message.id} className={message.role === "user" ? "text-right" : ""}>
                      <p className="mb-1 font-mono text-[9px] tracking-[0.16em] text-muted">
                        {message.role === "user" ? "YOU" : "NEXORA"}
                      </p>
                      <p
                        className={`inline-block max-w-[92%] whitespace-pre-wrap break-words rounded-xl px-3 py-2 text-left text-sm ${
                          message.role === "user"
                            ? "bg-accent text-white"
                            : "border border-line bg-elevated text-ink"
                        }`}
                      >
                        {message.content || (message.pending ? "…" : "")}
                      </p>
                    </article>
                  ))
                )}
                <div ref={messageEndRef} />
              </>
            ) : (
              <>
                {messages.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-line p-4 text-sm text-muted">
                    Full agent chat. Tool calls, SSE events, and voice state transitions are written
                    to DETAILED LOGS. Changes still require L0–L5 approval.
                  </div>
                ) : (
                  messages.map((message) => {
                    const tools = citationTools(message.citations);
                    const isUser = message.role === "user";
                    return (
                      <article key={message.id} className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
                        <div
                          className={`max-w-[94%] rounded-xl px-3 py-2 text-sm ${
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
                            <div className="mt-2 flex flex-wrap gap-1">
                              {tools.map((tool) => (
                                <span
                                  key={tool}
                                  className="rounded-full bg-surface px-2 py-0.5 font-mono text-[9px] text-muted"
                                >
                                  {tool}
                                </span>
                              ))}
                            </div>
                          ) : null}
                        </div>
                        {!isUser && (message.model_id || message.token_out > 0) ? (
                          <p className="mt-1 px-1 text-[10px] text-muted">
                            {message.model_id ?? "deterministic"} · {message.token_out} output tokens
                          </p>
                        ) : null}
                      </article>
                    );
                  })
                )}
                <div ref={messageEndRef} />
              </>
            )}

            <section className="rounded-xl border border-line">
              <header className="flex items-center justify-between border-b border-line px-3 py-2">
                <div>
                  <h3 className="font-mono text-[10px] tracking-[0.18em] text-accent">
                    PENDING APPROVALS
                  </h3>
                  <p className="mt-0.5 text-[10px] text-muted">Nothing runs until you approve.</p>
                </div>
                <Badge tone={proposals.length > 0 ? "warn" : "neutral"}>{proposals.length}</Badge>
              </header>
              <div className="space-y-2 p-3">
                {proposals.length === 0 ? (
                  <p className="text-[11px] text-muted">No actions are waiting.</p>
                ) : (
                  proposals.map((proposal) => (
                    <article key={proposal.id} className="rounded-lg border border-line p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="min-w-0 truncate font-mono text-[11px]" title={proposal.tool}>
                          {proposal.tool}
                        </span>
                        <span className="flex items-center gap-1">
                          <Badge tone="neutral">L{proposal.level}</Badge>
                          <Badge tone={proposalTone(proposal.risk)}>{proposal.risk}</Badge>
                        </span>
                      </div>
                      <pre className="mt-2 max-h-28 overflow-auto whitespace-pre-wrap break-words text-[10px] text-muted">
                        {proposal.preview_md}
                      </pre>
                      <p className="mt-1 text-[10px] text-muted">
                        Expires {new Date(proposal.expires_at).toLocaleString()}
                      </p>
                      <div className="mt-2 flex gap-2">
                        <Button size="sm" onClick={() => openApproval(proposal)}>
                          Approve
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => void rejectProposal(proposal)}
                          disabled={rejectingId === proposal.id}
                        >
                          Reject
                        </Button>
                      </div>
                    </article>
                  ))
                )}
              </div>
            </section>
          </div>

          <div className="border-t border-line p-3">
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
            <VoiceControls
              onTranscript={handleTranscript}
              onWakeCommand={(text) => {
                setDraft("");
                void streamReply(text, "voice");
              }}
              onVoiceSend={(text) => {
                setDraft("");
                void streamReply(text, "voice");
              }}
              onStop={stopFromVoice}
              onAudioLevel={handleAudioLevel}
              onVoiceState={handleVoiceState}
              onLiveTranscript={handleLiveTranscript}
              interruptToken={interruptToken}
              stopSignal={stopSignal}
              lastReply={lastReply}
              liveReplyText={liveReplyText}
              streaming={streaming}
              disabled={terminated}
            />
          </div>
          </section>
        </div>

        <aside
          aria-label="Vision and briefing panels"
          className="order-2 grid content-start gap-4 sm:grid-cols-2 lg:order-3 lg:col-span-2 lg:min-h-0 lg:overflow-y-auto lg:pr-1 xl:col-span-1 xl:grid-cols-1"
        >
          <VisionControls />

          <SoulCard />

          <TodayTabsCard />
        </aside>
      </div>

      <section className="card shrink-0 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-[10px] tracking-[0.2em] text-muted">CONTEXT</span>
          <div className="flex rounded-lg border border-line p-0.5" role="group" aria-label="Context mode">
            {JARVIS_CONTEXT_MODES.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => changeContextMode(item.id)}
                aria-pressed={contextMode === item.id}
                className={`rounded-md px-2.5 py-1 text-[11px] transition-colors ${
                  contextMode === item.id
                    ? "bg-accent text-white"
                    : "text-muted hover:bg-elevated hover:text-ink"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
          {contextTarget && contextOpen ? (
            <Link
              href={contextTarget}
              className="text-[11px] text-accent underline-offset-2 hover:underline"
            >
              {contextOpen}
            </Link>
          ) : null}
          <form
            className="ml-auto flex min-w-[260px] flex-1 gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              sendPrompt();
            }}
          >
            <label htmlFor="jarvis-prompt" className="sr-only">
              Jarvis prompt
            </label>
            <input
              id="jarvis-prompt"
              className="input min-w-0 flex-1"
              placeholder={
                terminated
                  ? "TERMINATED / PAUSED. Resume autonomy before sending."
                  : `Message via ${contextModeLabel(contextMode)} context…`
              }
              value={draft}
              maxLength={8000}
              disabled={streaming || terminated}
              onChange={(event) => {
                setDraft(event.target.value);
                setInterruptToken((token) => token + 1);
              }}
            />
            <Button type="submit" size="sm" disabled={streaming || terminated || !draft.trim()}>
              {streaming ? "STREAMING…" : "SEND"}
            </Button>
          </form>
        </div>
        <p className="mt-2 text-[11px] text-muted">{contextHint}</p>
      </section>

      {approveTarget ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="jarvis-approval-title"
        >
          <form
            className="card w-full max-w-md p-5"
            onSubmit={(event) => {
              event.preventDefault();
              void confirmApproval();
            }}
          >
            <div className="flex items-start justify-between gap-2">
              <h2 id="jarvis-approval-title" className="text-base font-semibold">
                Confirm with your password
              </h2>
              <Badge tone={proposalTone(approveTarget.risk)}>
                L{approveTarget.level} · {approveTarget.risk}
              </Badge>
            </div>
            <p className="mt-1 text-xs text-muted">
              You are about to approve{" "}
              <code className="rounded bg-elevated px-1 py-0.5 font-mono text-[11px]">
                {approveTarget.tool}
              </code>
              . This re-auth grant is single-use.
            </p>
            <pre className="mt-3 max-h-40 overflow-auto rounded-lg bg-elevated p-3 text-[11px] text-muted">
              {approveTarget.preview_md}
            </pre>
            <label htmlFor="jarvis-approval-password" className="label mt-4">
              Password
            </label>
            <input
              id="jarvis-approval-password"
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
                onClick={() => {
                  setApproveTarget(null);
                  setPassword("");
                  setApprovalError(null);
                }}
                disabled={approvalBusy}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={approvalBusy || !password}>
                {approvalBusy ? "Approving…" : "Approve"}
              </Button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
