"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { API_URL, ApiRequestError, apiFetch } from "@/lib/api";
import { getCsrfToken, mutate } from "@/lib/client";
import {
  proactiveDomainPath,
  proactivePriorityTone,
  proactiveSpeechText,
  summarizeProactiveCare,
} from "@/lib/proactive";
import type { ProactiveSuggestion } from "@/lib/types";
import { resolveServerLanguage, toSpeechText } from "@/lib/voice";

const SUGGESTIONS_PATH = "/api/v1/workflows/proactive/suggestions";

/**
 * Step 5 Proactive Care strip: open high/urgent suggestions only.
 *
 * Suggestions are proposals — "Read aloud" uses the Step 2 server TTS
 * (`/api/v1/voice/synthesize`, browser speech as fallback), "Open" jumps to
 * the owning NEXORA page, and "Dismiss" records the dismissal server-side.
 * Nothing here executes a suggested action.
 */
export function ProactiveCare() {
  const [items, setItems] = useState<ProactiveSuggestion[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const [dismissingId, setDismissingId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiFetch<unknown>(`${SUGGESTIONS_PATH}?status=open&limit=20`)
      .then((value) => {
        if (!cancelled) {
          setItems(summarizeProactiveCare(value));
          setLoaded(true);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError("Proactive Care is unavailable right now.");
          setLoaded(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const stopPlayback = () => {
    audioRef.current?.pause();
    audioRef.current = null;
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingId(null);
  };

  // Never leave speech playing after leaving the page.
  useEffect(() => {
    return () => {
      audioRef.current?.pause();
      if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const readAloud = async (suggestion: ProactiveSuggestion) => {
    if (speakingId === suggestion.id) {
      stopPlayback();
      return;
    }
    stopPlayback();
    const text = toSpeechText(proactiveSpeechText(suggestion)).slice(0, 4000);
    if (!text) return;
    setSpeakingId(suggestion.id);
    let played = false;
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(`${API_URL}/api/v1/voice/synthesize`, {
        method: "POST",
        credentials: "include",
        cache: "no-store",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf,
        },
        body: JSON.stringify({
          text,
          language: resolveServerLanguage("auto", text),
          gender: "female",
        }),
      });
      const contentType = (response.headers.get("content-type") ?? "").toLowerCase();
      if (response.ok && (contentType.includes("audio") || contentType.includes("mpeg"))) {
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        objectUrlRef.current = url;
        const audio = new Audio(url);
        audioRef.current = audio;
        audio.onended = () => setSpeakingId(null);
        audio.onerror = () => setSpeakingId(null);
        await audio.play();
        played = true;
      }
    } catch {
      played = false;
    }
    if (!played) {
      // Browser speech fallback (same text the server TTS would read).
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.onend = () => setSpeakingId(null);
        utterance.onerror = () => setSpeakingId(null);
        window.speechSynthesis.speak(utterance);
        played = true;
      }
    }
    if (!played) setSpeakingId(null);
  };

  const dismiss = async (suggestion: ProactiveSuggestion) => {
    setDismissingId(suggestion.id);
    setError(null);
    try {
      await mutate<unknown>(`${SUGGESTIONS_PATH}/${suggestion.id}/dismiss`, {
        method: "POST",
      });
      if (speakingId === suggestion.id) stopPlayback();
      setItems((current) => current.filter((item) => item.id !== suggestion.id));
    } catch (dismissError) {
      setError(
        dismissError instanceof ApiRequestError
          ? dismissError.message
          : "Could not dismiss this alert. Try again.",
      );
    } finally {
      setDismissingId(null);
    }
  };

  const urgentCount = items.filter((item) => item.priority === "urgent").length;

  return (
    <section className="card overflow-hidden" aria-label="Proactive Care">
      <header className="flex items-center justify-between gap-2 border-b border-line px-3 py-2.5">
        <div>
          <h2 className="font-mono text-[11px] tracking-[0.2em] text-accent">PROACTIVE CARE</h2>
          <p className="mt-0.5 text-[11px] text-muted">
            Urgent suggestions — nothing runs without your approval.
          </p>
        </div>
        {loaded && !error ? (
          items.length === 0 ? (
            <Badge tone="ok">ALL CLEAR</Badge>
          ) : urgentCount > 0 ? (
            <Badge tone="danger">{urgentCount} URGENT</Badge>
          ) : (
            <Badge tone="warn">{items.length} HIGH</Badge>
          )
        ) : null}
      </header>

      <div className="space-y-2.5 p-3">
        {error ? (
          <p className="text-xs text-muted" role="status">
            {error}
          </p>
        ) : !loaded ? (
          <p className="text-xs text-muted">Checking proactive care…</p>
        ) : items.length === 0 ? (
          <p className="text-xs text-muted">No urgent proactive alerts. All clear.</p>
        ) : (
          items.map((suggestion) => (
            <article
              key={suggestion.id}
              className="space-y-2 rounded-lg border border-line bg-elevated p-2.5"
            >
              <div className="flex items-start justify-between gap-2">
                <h3 className="min-w-0 text-sm font-medium text-ink">{suggestion.title}</h3>
                <Badge tone={proactivePriorityTone(suggestion.priority)}>
                  {suggestion.priority.toUpperCase()}
                </Badge>
              </div>
              {suggestion.description ? (
                <p className="line-clamp-2 text-xs text-muted">{suggestion.description}</p>
              ) : null}
              <div className="flex flex-wrap gap-1.5">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => void readAloud(suggestion)}
                  aria-pressed={speakingId === suggestion.id}
                >
                  {speakingId === suggestion.id ? "Stop" : "Read aloud"}
                </Button>
                <Link
                  href={proactiveDomainPath(suggestion.domain)}
                  className="inline-flex h-8 items-center rounded-lg border border-line bg-surface px-3 text-xs font-medium text-ink transition-colors hover:bg-elevated"
                >
                  Open
                </Link>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => void dismiss(suggestion)}
                  disabled={dismissingId === suggestion.id}
                >
                  {dismissingId === suggestion.id ? "Dismissing…" : "Dismiss"}
                </Button>
              </div>
            </article>
          ))
        )}
      </div>
    </section>
  );
}
