"use client";

import { ApiRequestError, apiFetch } from "./api";
import type { SessionResponse } from "./types";

let cached: { csrf: string; at: number } | null = null;
const CACHE_MS = 60_000;

export async function getCsrfToken(force = false): Promise<string> {
  const now = Date.now();
  if (!force && cached && now - cached.at < CACHE_MS) {
    return cached.csrf;
  }
  const session = await apiFetch<SessionResponse>("/api/v1/auth/session");
  cached = { csrf: session.csrf_token, at: now };
  return session.csrf_token;
}

export function clearCsrfCache(): void {
  cached = null;
}

/**
 * Perform a state-changing request with the synchronizer CSRF token.
 * A single retry handles the case where the cached token belongs to a
 * session that was revoked or rotated between page load and submit.
 */
export async function mutate<T>(
  path: string,
  init: RequestInit & { json?: unknown } = {},
): Promise<T> {
  const csrf = await getCsrfToken();
  try {
    return await apiFetch<T>(path, {
      ...init,
      headers: { ...(init.headers ?? {}), "X-CSRF-Token": csrf },
    });
  } catch (error) {
    if (error instanceof ApiRequestError && error.code === "CSRF_FAILED" && error.status === 403) {
      const refreshed = await getCsrfToken(true);
      return apiFetch<T>(path, {
        ...init,
        headers: { ...(init.headers ?? {}), "X-CSRF-Token": refreshed },
      });
    }
    throw error;
  }
}
