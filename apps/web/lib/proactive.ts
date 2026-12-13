import type { ProactivePriority, ProactiveSuggestion } from "./types";

export type { ProactivePriority, ProactiveSuggestion };

export const PROACTIVE_PRIORITIES: readonly ProactivePriority[] = [
  "low",
  "normal",
  "high",
  "urgent",
];

/** Priorities that surface in the Jarvis Proactive Care strip. */
export const PROACTIVE_CARE_PRIORITIES: readonly ProactivePriority[] = ["high", "urgent"];

const DOMAIN_PATHS: Record<string, string> = {
  productivity: "/productivity",
  projects: "/projects",
  goals: "/goals",
  integrations: "/integrations",
  ai: "/ai-models",
};

/** Where "Open" takes the owner for a suggestion domain (safe fallback: dashboard). */
export function proactiveDomainPath(domain: string): string {
  return DOMAIN_PATHS[domain] ?? "/dashboard";
}

export function isProactiveCareSuggestion(value: unknown): value is ProactiveSuggestion {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const row = value as Record<string, unknown>;
  return (
    typeof row.id === "string" &&
    typeof row.title === "string" &&
    row.title.trim().length > 0 &&
    typeof row.priority === "string" &&
    (PROACTIVE_CARE_PRIORITIES as readonly string[]).includes(row.priority) &&
    row.status === "open"
  );
}

/**
 * Filter an unknown suggestions payload down to the open high/urgent items
 * for the Proactive Care strip: validated, de-duplicated by id, urgent first,
 * capped. Invalid rows are dropped rather than rendered half-empty.
 */
export function summarizeProactiveCare(
  value: unknown,
  limit = 3,
): ProactiveSuggestion[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const items: ProactiveSuggestion[] = [];
  for (const raw of value) {
    if (!isProactiveCareSuggestion(raw) || seen.has(raw.id)) continue;
    seen.add(raw.id);
    items.push({
      id: raw.id,
      kind: typeof raw.kind === "string" ? raw.kind : "proactive",
      title: raw.title.trim(),
      description: typeof raw.description === "string" ? raw.description : "",
      priority: raw.priority,
      domain: typeof raw.domain === "string" && raw.domain ? raw.domain : "productivity",
      source_ref: typeof raw.source_ref === "string" ? raw.source_ref : null,
      suggested_action:
        typeof raw.suggested_action === "object" && raw.suggested_action !== null
          ? (raw.suggested_action as Record<string, unknown>)
          : {},
      status: raw.status,
      created_at: typeof raw.created_at === "string" ? raw.created_at : "",
      separated_from_executed_actions: raw.separated_from_executed_actions === true,
    });
  }
  items.sort((a, b) => {
    const rank = (item: ProactiveSuggestion) => (item.priority === "urgent" ? 0 : 1);
    return rank(a) - rank(b);
  });
  return items.slice(0, Math.max(0, limit));
}

/** Spoken summary for the "Read aloud" action (title first, then the note). */
export function proactiveSpeechText(suggestion: ProactiveSuggestion): string {
  const parts = [suggestion.title.trim()];
  if (suggestion.description.trim()) parts.push(suggestion.description.trim());
  parts.push("Approval is required in NEXORA before anything is done.");
  return parts.join(". ");
}

export function proactivePriorityTone(
  priority: ProactivePriority,
): "danger" | "warn" | "neutral" {
  if (priority === "urgent") return "danger";
  if (priority === "high") return "warn";
  return "neutral";
}
