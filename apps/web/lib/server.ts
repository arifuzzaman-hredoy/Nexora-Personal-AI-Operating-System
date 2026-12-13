import { cookies } from "next/headers";
import { cache } from "react";

import type {
  AIProviderRecord,
  ConversationSummary,
  EmbeddingConfigRecord,
  HealthResponse,
  MemoryStats,
  SessionResponse,
  SettingsResponse,
  SetupStatus,
  UsageResponse,
} from "./types";

// Server-to-server calls go straight to the API, forwarding the cookie that
// the browser sent to the Next.js origin (the /api rewrite path is browser-facing).
const SERVER_API_URL = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";

type ServerResult<T> =
  | { data: T | null; reachable: true }
  | { data: null; reachable: false };

/** Server-side API deadline: fail fast instead of hanging a page render
 *  on a cold/slow backend (the layout shows its unreachable state instead). */
const SERVER_FETCH_TIMEOUT_MS = 15_000;

export async function serverGet<T>(path: string): Promise<ServerResult<T>> {
  const cookieStore = await cookies();
  try {
    const response = await fetch(`${SERVER_API_URL}${path}`, {
      headers: { cookie: cookieStore.toString(), accept: "application/json" },
      cache: "no-store",
      signal: AbortSignal.timeout(SERVER_FETCH_TIMEOUT_MS),
    });
    if (!response.ok) {
      return { data: null, reachable: true };
    }
    return { data: (await response.json()) as T, reachable: true };
  } catch {
    return { data: null, reachable: false };
  }
}

// cache(): layout + page in the same request share ONE session fetch
// instead of a sequential duplicate round-trip to the API.
export const getServerSession = cache(
  (): Promise<ServerResult<SessionResponse>> =>
    serverGet<SessionResponse>("/api/v1/auth/session"),
);
export const getServerHealth = () => serverGet<HealthResponse>("/api/v1/system/health");
export const getServerSettings = () => serverGet<SettingsResponse>("/api/v1/settings");
export const getServerSessions = () => serverGet<import("./types").SessionInfo[]>("/api/v1/auth/sessions");
export const getSetupStatus = () => serverGet<SetupStatus>("/api/v1/auth/setup-status");
export const getServerConversations = () =>
  serverGet<ConversationSummary[]>("/api/v1/conversations?limit=50");
export const getServerUsage = () => serverGet<UsageResponse>("/api/v1/ai/usage");
export const getServerMemoryStats = () => serverGet<MemoryStats>("/api/v1/memory/stats");
export const getServerAIProviders = () => serverGet<AIProviderRecord[]>("/api/v1/ai/providers");
export const getServerEmbeddingConfig = () =>
  serverGet<EmbeddingConfigRecord>("/api/v1/ai/embeddings");
export const getServerReadiness = () =>
  serverGet<import("./types").ReadinessRecord>("/api/v1/system/readiness");
export const getServerFreePolicy = () =>
  serverGet<import("./types").FreePolicyRecord>("/api/v1/ai/free-policy");
export const getServerModels = () =>
  serverGet<import("./types").ModelRecord[]>("/api/v1/ai/models");
export const getServerAgentModels = () =>
  serverGet<import("./types").AgentAssignmentRecord[]>("/api/v1/ai/agent-models");
