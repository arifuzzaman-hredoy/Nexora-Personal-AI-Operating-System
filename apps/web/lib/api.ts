import type { ErrorEnvelope } from "./types";

// Empty by default: the browser calls its own origin and Next rewrites /api/*
// to the FastAPI service. Override only when pointing at a separate origin.
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    code: string,
    requestId: string | null,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== "object" || value === null) return false;
  const maybe = value as { error?: unknown };
  return typeof maybe.error === "object" && maybe.error !== null;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit & { json?: unknown } = {},
): Promise<T> {
  const { json, headers, ...rest } = init;
  const response = await fetch(`${API_URL}${path}`, {
    ...rest,
    credentials: "include",
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(json !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(headers ?? {}),
    },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  const payload: unknown = text ? JSON.parse(text) : null;

  if (!response.ok) {
    if (isErrorEnvelope(payload)) {
      throw new ApiRequestError(
        payload.error.message,
        response.status,
        payload.error.code,
        payload.error.request_id,
        payload.error.details,
      );
    }
    throw new ApiRequestError(
      "The service returned an unexpected response",
      response.status,
      "UNEXPECTED_RESPONSE",
      null,
    );
  }

  return payload as T;
}
