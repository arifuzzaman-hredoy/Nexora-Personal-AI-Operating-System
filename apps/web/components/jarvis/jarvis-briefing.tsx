"use client";

import { useEffect, useState, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiRequestError, apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";
import type {
  SoulPersonality,
  SoulPreset,
  SoulTone,
  VisionLanguage,
} from "@/lib/types";
import {
  DEFAULT_SOUL_PRESET,
  SOUL_LANGUAGES,
  SOUL_PERSONALITIES,
  SOUL_TONES,
  normalizeSoulPreset,
  soulLanguageLabel,
  soulPresetSummary,
  summarizeHeadlines,
  summarizeTodayTasks,
} from "@/lib/vision";

function CardHeader({ title, hint, badge }: { title: string; hint: string; badge?: ReactNode }) {
  return (
    <header className="flex items-center justify-between gap-2 border-b border-line px-3 py-2.5">
      <div>
        <h2 className="font-mono text-[11px] tracking-[0.2em] text-accent">{title}</h2>
        <p className="mt-0.5 text-[11px] text-muted">{hint}</p>
      </div>
      {badge}
    </header>
  );
}

const selectClassName =
  "h-9 w-full rounded-lg border border-line bg-surface px-2 text-sm text-ink focus:border-accent focus:outline-none";

/** SOUL preset editor (personality / tone / reply language), persisted server-side. */
export function SoulCard() {
  const [preset, setPreset] = useState<SoulPreset>({ ...DEFAULT_SOUL_PRESET });
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiFetch<unknown>("/api/v1/ai/soul")
      .then((value) => {
        if (!cancelled) setPreset(normalizeSoulPreset(value));
      })
      .catch(() => {
        if (!cancelled) setError("Could not load your saved SOUL preset; showing defaults.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const save = async () => {
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      const result = await mutate<unknown>("/api/v1/ai/soul", {
        method: "PUT",
        json: {
          personality: preset.personality,
          tone: preset.tone,
          language: preset.language,
        },
      });
      setPreset(normalizeSoulPreset(result));
      setSaved(true);
    } catch (saveError) {
      setError(
        saveError instanceof ApiRequestError
          ? saveError.message
          : "Could not save the SOUL preset. Try again.",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="card overflow-hidden" aria-label="SOUL preset">
      <CardHeader
        title="SOUL"
        hint={soulPresetSummary(preset)}
        badge={
          <Badge tone={preset.is_custom ? "ok" : "neutral"}>
            {preset.is_custom ? "CUSTOM" : "DEFAULT"}
          </Badge>
        }
      />
      <div className="space-y-2.5 p-3">
        <label className="block space-y-1">
          <span className="font-mono text-[10px] tracking-[0.14em] text-muted">PERSONALITY</span>
          <select
            value={preset.personality}
            onChange={(event) =>
              setPreset((current) => ({
                ...current,
                personality: event.target.value as SoulPersonality,
              }))
            }
            className={selectClassName}
            aria-label="SOUL personality"
          >
            {SOUL_PERSONALITIES.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="block space-y-1">
            <span className="font-mono text-[10px] tracking-[0.14em] text-muted">TONE</span>
            <select
              value={preset.tone}
              onChange={(event) =>
                setPreset((current) => ({
                  ...current,
                  tone: event.target.value as SoulTone,
                }))
              }
              className={selectClassName}
              aria-label="SOUL tone"
            >
              {SOUL_TONES.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
          <label className="block space-y-1">
            <span className="font-mono text-[10px] tracking-[0.14em] text-muted">REPLY LANGUAGE</span>
            <select
              value={preset.language}
              onChange={(event) =>
                setPreset((current) => ({
                  ...current,
                  language: event.target.value as VisionLanguage,
                }))
              }
              className={selectClassName}
              aria-label="SOUL reply language"
            >
              {SOUL_LANGUAGES.map((option) => (
                <option key={option} value={option}>
                  {soulLanguageLabel(option)}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" onClick={() => void save()} disabled={saving}>
            {saving ? "Saving…" : "Save SOUL"}
          </Button>
          {saved ? <span className="text-xs text-ok">SOUL saved.</span> : null}
        </div>
        {error ? (
          <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">
            {error}
          </p>
        ) : null}
      </div>
    </section>
  );
}

/** TODAY HEADLINES — free RSS via the backend briefing endpoint (cached 15 min). */
export function HeadlinesCard() {
  const [items, setItems] = useState<{ title: string; url: string; source: string }[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiFetch<unknown>("/api/v1/ai/briefing/headlines?language=auto")
      .then((value) => {
        if (!cancelled) setItems(summarizeHeadlines(value));
      })
      .catch(() => {
        if (!cancelled) setError("Headlines are unavailable right now.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="card overflow-hidden" aria-label="Today headlines">
      <CardHeader title="TODAY HEADLINES" hint="Free public RSS · refreshed periodically" />
      <div className="p-3">
        {error ? (
          <p className="text-xs text-muted" role="status">
            {error}
          </p>
        ) : items.length === 0 ? (
          <p className="text-xs text-muted">Loading headlines…</p>
        ) : (
          <ul className="space-y-2.5">
            {items.map((item) => (
              <li key={item.title}>
                {item.url ? (
                  <a
                    href={item.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sm text-ink hover:text-accent hover:underline"
                  >
                    {item.title}
                  </a>
                ) : (
                  <span className="text-sm text-ink">{item.title}</span>
                )}
                <span className="block font-mono text-[10px] text-muted">{item.source}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

/** TODAY TASKS — due/overdue tasks from the productivity system. */
export function TodayTasksCard() {
  const [tasks, setTasks] = useState<
    { id: string; title: string; priority: string; overdue: boolean }[]
  >([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiFetch<unknown>("/api/v1/ai/briefing/tasks")
      .then((value) => {
        if (!cancelled) {
          setTasks(summarizeTodayTasks(value));
          setLoaded(true);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError("Today tasks are unavailable right now.");
          setLoaded(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="card overflow-hidden" aria-label="Today tasks">
      <CardHeader title="TODAY TASKS" hint="Due today and overdue, from your task list" />
      <div className="p-3">
        {error ? (
          <p className="text-xs text-muted" role="status">
            {error}
          </p>
        ) : !loaded ? (
          <p className="text-xs text-muted">Loading today tasks…</p>
        ) : tasks.length === 0 ? (
          <p className="text-xs text-muted">Nothing due today. Clear schedule.</p>
        ) : (
          <ul className="space-y-2">
            {tasks.map((task) => (
              <li key={task.id} className="flex items-start justify-between gap-2">
                <span className="min-w-0 text-sm text-ink">{task.title}</span>
                <span className="flex shrink-0 items-center gap-1.5">
                  <span className="font-mono text-[10px] uppercase text-muted">{task.priority}</span>
                  {task.overdue ? <Badge tone="danger">OVERDUE</Badge> : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

/** TODAY — tabbed Headlines | Tasks card so the right rail never clips. */
export function TodayTabsCard() {
  const [tab, setTab] = useState<"headlines" | "tasks">("headlines");
  const tabClass = (active: boolean) =>
    `rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
      active ? "bg-accent text-white" : "text-muted hover:text-ink"
    }`;
  return (
    <section className="card overflow-hidden" aria-label="Today">
      <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2.5">
        <h2 className="font-mono text-[11px] tracking-[0.2em] text-accent">TODAY</h2>
        <div className="flex rounded-lg border border-line p-0.5" role="tablist" aria-label="Today panels">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "headlines"}
            onClick={() => setTab("headlines")}
            className={tabClass(tab === "headlines")}
          >
            Headlines
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "tasks"}
            onClick={() => setTab("tasks")}
            className={tabClass(tab === "tasks")}
          >
            Tasks
          </button>
        </div>
      </div>
      <div className="[&>section]:border-0 [&>section]:shadow-none [&>section>header]:hidden">
        {tab === "headlines" ? <HeadlinesCard /> : <TodayTasksCard />}
      </div>
    </section>
  );
}
