import type { VoiceState } from "./voice";

export type JarvisVisualMode = "male" | "female" | "orb";
export type JarvisTab = "audio" | "voice" | "detailed";
export type JarvisConversationMode = "voice" | "agent";
export type JarvisContextMode = "web" | "model" | "control";
export type JarvisNodeKey = "memory" | "skills" | "pc" | "pattern";
export type JarvisNodeStatus = "online" | "degraded" | "offline";
export type JarvisLogKind =
  | "audio"
  | "voice"
  | "tool"
  | "sse"
  | "approval"
  | "system"
  | "error";

export type JarvisLogEntry = {
  id: string;
  at: number;
  kind: JarvisLogKind;
  message: string;
  detail: string | null;
};

export type JarvisNode = {
  key: JarvisNodeKey;
  label: string;
  metric: string;
  detail: string;
  status: JarvisNodeStatus;
  source: string;
};

export const JARVIS_VISUAL_MODES: readonly JarvisVisualMode[] = [
  "male",
  "female",
  "orb",
];
export const JARVIS_DEFAULT_VISUAL_MODE: JarvisVisualMode = "orb";

export const JARVIS_TABS: readonly { id: JarvisTab; label: string }[] = [
  { id: "audio", label: "AUDIO LOG" },
  { id: "voice", label: "VOICE INPUT" },
  { id: "detailed", label: "DETAILED LOGS" },
];

export const JARVIS_NODE_ORDER: readonly JarvisNodeKey[] = [
  "memory",
  "skills",
  "pc",
  "pattern",
];

export const JARVIS_CONTEXT_MODES: readonly {
  id: JarvisContextMode;
  label: string;
  hint: string;
}[] = [
  { id: "web", label: "Web", hint: "Chat uses the current web context." },
  { id: "model", label: "Model", hint: "Open AI Models to route providers." },
  { id: "control", label: "Control", hint: "Open Computer Control for devices." },
];

const NODE_LABELS: Record<JarvisNodeKey, string> = {
  memory: "MEMORY",
  skills: "SKILLS",
  pc: "PC",
  pattern: "PATTERN",
};

const NODE_SOURCES: Record<JarvisNodeKey, string> = {
  memory: "/api/v1/memory/stats",
  skills: "/api/v1/ai-automation/tools",
  pc: "/api/v1/computer/status",
  pattern: "/api/v1/workflows/executions",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asBoolean(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function offlineNode(key: JarvisNodeKey, detail: string): JarvisNode {
  return {
    key,
    label: NODE_LABELS[key],
    metric: "--",
    detail,
    status: "offline",
    source: NODE_SOURCES[key],
  };
}

export function initialJarvisNodes(): Record<JarvisNodeKey, JarvisNode> {
  return {
    memory: offlineNode("memory", "Waiting for memory sync"),
    skills: offlineNode("skills", "Waiting for capability sync"),
    pc: offlineNode("pc", "Waiting for computer status"),
    pattern: offlineNode("pattern", "Waiting for workflow telemetry"),
  };
}

export function summarizeMemoryNode(value: unknown): JarvisNode {
  if (!isRecord(value)) return offlineNode("memory", "Memory endpoint unavailable");
  const total = asNumber(value.total);
  if (total === null) return offlineNode("memory", "Memory stats missing");
  const confirmed = asNumber(value.confirmed) ?? 0;
  const conflicts = asNumber(value.open_conflicts) ?? 0;
  return {
    key: "memory",
    label: NODE_LABELS.memory,
    metric: `${total} items`,
    detail:
      conflicts > 0
        ? `${conflicts} open conflict${conflicts === 1 ? "" : "s"}`
        : `${confirmed} confirmed`,
    status: conflicts > 0 ? "degraded" : "online",
    source: NODE_SOURCES.memory,
  };
}

export function summarizeSkillsNode(
  tools: unknown,
  readiness: unknown,
): JarvisNode {
  const toolRows = Array.isArray(tools) ? tools : null;
  const ready = isRecord(readiness) ? asBoolean(readiness.ready) : null;
  if (!toolRows) return offlineNode("skills", "Capability registry unavailable");
  const core = ready === null ? "core unknown" : ready ? "core ready" : "core degraded";
  return {
    key: "skills",
    label: NODE_LABELS.skills,
    metric: `${toolRows.length} capabilities`,
    detail: core,
    status: ready === false ? "degraded" : "online",
    source: NODE_SOURCES.skills,
  };
}

export function summarizeComputerNode(value: unknown): JarvisNode {
  if (!isRecord(value)) return offlineNode("pc", "Computer agent unavailable");
  const enabled = asBoolean(value.enabled);
  const paused = asBoolean(value.autonomy_paused) ?? false;
  const providers = isRecord(value.providers)
    ? Object.values(value.providers).filter(
        (provider) => !isRecord(provider) || provider.available !== false,
      ).length
    : 0;
  if (enabled === false) {
    return {
      key: "pc",
      label: NODE_LABELS.pc,
      metric: "disabled",
      detail: "Computer control is off",
      status: "degraded",
      source: NODE_SOURCES.pc,
    };
  }
  return {
    key: "pc",
    label: NODE_LABELS.pc,
    metric: `${providers} providers`,
    detail: paused ? "Autonomy paused" : "Agent online",
    status: paused ? "degraded" : "online",
    source: NODE_SOURCES.pc,
  };
}

export function summarizePatternNode(value: unknown): JarvisNode {
  if (!Array.isArray(value)) return offlineNode("pattern", "Workflow telemetry unavailable");
  const active = value.filter((row) => {
    if (!isRecord(row)) return false;
    const status = asString(row.status);
    return (
      status === "queued" ||
      status === "running" ||
      status === "awaiting_approval"
    );
  }).length;
  const latest = value.length > 0 && isRecord(value[0]) ? asString(value[0].status) : null;
  return {
    key: "pattern",
    label: NODE_LABELS.pattern,
    metric: `${value.length} recent`,
    detail:
      active > 0
        ? `${active} active run${active === 1 ? "" : "s"}`
        : latest
          ? `Last run ${latest}`
          : "No recent executions",
    status: "online",
    source: NODE_SOURCES.pattern,
  };
}

export function nodeStatusLabel(status: JarvisNodeStatus): string {
  if (status === "online") return "ONLINE";
  if (status === "degraded") return "DEGRADED";
  return "OFFLINE";
}

export function nodeTone(
  status: JarvisNodeStatus,
): "ok" | "warn" | "danger" | "neutral" {
  if (status === "online") return "ok";
  if (status === "degraded") return "warn";
  return "danger";
}

export function hudStatusLabel(
  terminated: boolean,
  autonomyPaused: boolean,
): string {
  return terminated || autonomyPaused ? "TERMINATED / PAUSED" : "SYSTEM ACTIVE";
}

export function clampAudioLevel(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(1, value));
}

/** Gentle deterministic pulse used by the orb and the fallback renderer. */
export function orbPulseMultiplier(
  level: number,
  state: VoiceState,
  phase: number,
): number {
  const base = { idle: 0.02, listening: 0.06, thinking: 0.04, speaking: 0.12 }[
    state
  ];
  const wobble =
    Math.sin(phase) * (state === "speaking" ? 0.08 : state === "listening" ? 0.05 : 0.025);
  return 1 + clampAudioLevel(level) * 0.28 + base + wobble;
}

export function visualModeLabel(mode: JarvisVisualMode): string {
  return mode.toUpperCase();
}

export function contextModeLabel(mode: JarvisContextMode): string {
  return mode.toUpperCase();
}

export function contextModeTarget(mode: JarvisContextMode): string | null {
  if (mode === "model") return "/ai-models";
  if (mode === "control") return "/computer-control";
  return null;
}

export function contextModeOpenLabel(mode: JarvisContextMode): string | null {
  if (mode === "model") return "Open AI Models";
  if (mode === "control") return "Open Computer Control";
  return null;
}

export function logKindLabel(kind: JarvisLogKind): string {
  return kind.toUpperCase();
}

export function formatClock(at: number): string {
  return new Date(at).toISOString().slice(11, 19);
}

export function formatLogLine(entry: JarvisLogEntry): string {
  const prefix = `[${formatClock(entry.at)}] ${logKindLabel(entry.kind)}`;
  return entry.detail ? `${prefix} ${entry.message} :: ${entry.detail}` : `${prefix} ${entry.message}`;
}

export function filterJarvisLogs(
  entries: JarvisLogEntry[],
  tab: JarvisTab,
): JarvisLogEntry[] {
  if (tab === "detailed") return entries;
  if (tab === "voice") return entries.filter((entry) => entry.kind === "voice");
  return entries.filter(
    (entry) =>
      entry.kind === "audio" ||
      entry.kind === "voice" ||
      entry.kind === "system",
  );
}

export function createJarvisLogEntry(
  kind: JarvisLogKind,
  message: string,
  at: number = Date.now(),
  detail?: string | null,
): JarvisLogEntry {
  return {
    id: `${at.toString(36)}-${kind}-${Math.random().toString(36).slice(2, 8)}`,
    at,
    kind,
    message,
    detail: detail && detail.trim() ? detail : null,
  };
}

export function appendJarvisLog(
  entries: JarvisLogEntry[],
  entry: JarvisLogEntry,
  limit = 180,
): JarvisLogEntry[] {
  const next = [...entries, entry];
  return next.length > limit ? next.slice(next.length - limit) : next;
}

/**
 * Convert a chat SSE event into a compact HUD log line. Token events are
 * intentionally skipped: individual tokens would flood the detailed log.
 */
export function summarizeSseEvent(
  event: string,
  data: Record<string, unknown>,
): { kind: JarvisLogKind; message: string; detail: string | null } | null {
  if (event === "run_started") {
    return {
      kind: "sse",
      message: "Run started",
      detail: asString(data.run_id),
    };
  }
  if (event === "step") {
    const kind = asString(data.kind) ?? "step";
    if (kind === "tool") {
      const tool = asString(data.tool) ?? "tool";
      const status = asString(data.status) ?? "unknown";
      const level = asNumber(data.level);
      const duration = asNumber(data.duration_ms);
      return {
        kind: "tool",
        message: `${tool} -> ${status}`,
        detail: [level === null ? null : `L${level}`, duration === null ? null : `${duration} ms`]
          .filter(Boolean)
          .join(" · ") || null,
      };
    }
    if (kind === "verify") {
      return {
        kind: "sse",
        message: "Verification complete",
        detail: `${asNumber(data.citations) ?? 0} citations`,
      };
    }
    return { kind: "sse", message: `Plan step ${kind}`, detail: null };
  }
  if (event === "proposal") {
    const tool = asString(data.tool) ?? "action";
    const level = asNumber(data.level);
    const risk = asString(data.risk) ?? "unknown";
    return {
      kind: "approval",
      message: `${tool} awaits approval`,
      detail: `${level === null ? "L?" : `L${level}`} · ${risk}`,
    };
  }
  if (event === "synthesis_started") {
    return {
      kind: "sse",
      message: "Synthesis started",
      detail: `${asNumber(data.proposals) ?? 0} proposal(s)`,
    };
  }
  if (event === "done") {
    return {
      kind: "sse",
      message: "Run finished",
      detail: asString(data.status),
    };
  }
  if (event === "error") {
    return {
      kind: "error",
      message: asString(data.message) ?? "Run failed",
      detail: asString(data.code),
    };
  }
  if (event === "token") return null;
  return { kind: "sse", message: `SSE ${event}`, detail: null };
}
