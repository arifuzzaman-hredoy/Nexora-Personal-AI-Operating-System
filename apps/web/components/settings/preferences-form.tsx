"use client";

import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api";
import { mutate } from "@/lib/client";
import type { OperatingMode, SettingsResponse } from "@/lib/types";

const MODES: { value: OperatingMode; label: string; description: string }[] = [
  { value: "manual", label: "Manual", description: "Observe, analyze, and propose only." },
  { value: "assisted", label: "Assisted", description: "Prepare actions and ask before running." },
  { value: "autonomous", label: "Autonomous", description: "Routine work within granted limits." },
];

const WEEK_DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

function applyTheme(theme: string) {
  if (typeof document === "undefined") return;
  const dark =
    theme === "dark" ||
    (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
  if (theme === "system") {
    window.localStorage.removeItem("nexora-theme");
  } else {
    window.localStorage.setItem("nexora-theme", theme);
  }
}

export function PreferencesForm({
  initial,
  elevated,
}: {
  initial: SettingsResponse;
  elevated: boolean;
}) {
  const [form, setForm] = useState({
    timezone: initial.timezone,
    locale: initial.locale,
    currency: initial.currency,
    units: initial.units,
    week_start: initial.week_start,
    daily_brief_time: initial.daily_brief_time ? initial.daily_brief_time.slice(0, 5) : "",
    theme: initial.theme,
    operating_mode: initial.operating_mode,
  });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function update<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((current) => ({ ...current, [key]: value }));
    setMessage(null);
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await mutate<SettingsResponse>("/api/v1/settings", {
        method: "PATCH",
        json: {
          timezone: form.timezone,
          locale: form.locale,
          currency: form.currency.toUpperCase(),
          units: form.units,
          week_start: form.week_start,
          daily_brief_time: form.daily_brief_time ? `${form.daily_brief_time}:00` : null,
          theme: form.theme,
          operating_mode: form.operating_mode,
        },
      });
      applyTheme(updated.theme);
      setForm((current) => ({ ...current, theme: updated.theme }));
      setMessage("Preferences saved.");
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Could not save preferences.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="timezone">
            Timezone
          </label>
          <input
            id="timezone"
            className="input"
            value={form.timezone}
            onChange={(event) => update("timezone", event.target.value)}
            placeholder="Asia/Dhaka"
            list="timezone-options"
          />
          <datalist id="timezone-options">
            <option value="UTC" />
            <option value="Asia/Dhaka" />
            <option value="Asia/Kolkata" />
            <option value="Europe/London" />
            <option value="America/New_York" />
            <option value="America/Los_Angeles" />
          </datalist>
        </div>
        <div>
          <label className="label" htmlFor="locale">
            Locale
          </label>
          <input
            id="locale"
            className="input"
            value={form.locale}
            onChange={(event) => update("locale", event.target.value)}
            placeholder="en-US"
          />
        </div>
        <div>
          <label className="label" htmlFor="currency">
            Currency
          </label>
          <input
            id="currency"
            className="input uppercase"
            maxLength={3}
            value={form.currency}
            onChange={(event) => update("currency", event.target.value.toUpperCase())}
            placeholder="USD"
          />
        </div>
        <div>
          <label className="label" htmlFor="units">
            Units
          </label>
          <select
            id="units"
            className="input"
            value={form.units}
            onChange={(event) => update("units", event.target.value)}
          >
            <option value="metric">Metric</option>
            <option value="imperial">Imperial</option>
          </select>
        </div>
        <div>
          <label className="label" htmlFor="week_start">
            Week starts on
          </label>
          <select
            id="week_start"
            className="input"
            value={form.week_start}
            onChange={(event) => update("week_start", Number(event.target.value))}
          >
            {WEEK_DAYS.map((day, index) => (
              <option key={day} value={index}>
                {day}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="daily_brief">
            Daily brief time
          </label>
          <input
            id="daily_brief"
            type="time"
            className="input"
            value={form.daily_brief_time}
            onChange={(event) => update("daily_brief_time", event.target.value)}
          />
        </div>
        <div>
          <label className="label" htmlFor="theme">
            Theme
          </label>
          <select
            id="theme"
            className="input"
            value={form.theme}
            onChange={(event) => update("theme", event.target.value as typeof form.theme)}
          >
            <option value="system">System</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </select>
        </div>
      </div>

      <fieldset>
        <legend className="label">Operating mode</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {MODES.map((mode) => {
            const selected = form.operating_mode === mode.value;
            return (
              <label
                key={mode.value}
                className={`cursor-pointer rounded-lg border p-3 text-sm transition-colors ${
                  selected
                    ? "border-accent bg-accent-soft"
                    : "border-line bg-surface hover:bg-elevated"
                }`}
              >
                <input
                  type="radio"
                  name="operating_mode"
                  className="sr-only"
                  value={mode.value}
                  checked={selected}
                  onChange={() => update("operating_mode", mode.value)}
                />
                <span className="block font-medium">{mode.label}</span>
                <span className="mt-0.5 block text-xs text-muted">{mode.description}</span>
              </label>
            );
          })}
        </div>
        {elevated ? (
          <p className="mt-2 text-[11px] text-warn">
            Changing the operating mode is audited, and wider modes never bypass approval.
          </p>
        ) : null}
      </fieldset>

      {error ? (
        <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger">
          {error}
        </p>
      ) : null}
      {message ? (
        <p className="rounded-lg bg-ok-soft px-3 py-2 text-xs text-ok">{message}</p>
      ) : null}

      <div className="flex justify-end">
        <Button type="submit" disabled={busy}>
          {busy ? "Saving…" : "Save preferences"}
        </Button>
      </div>
    </form>
  );
}
