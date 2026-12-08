"use client";

import { useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

interface JournalEntry {
  id: string;
  entry_date: string;
  mood: number;
  energy: number;
  stress: number;
  notes?: string;
}

export function WellnessJournal() {
  const [entries, setEntries] = useState<JournalEntry[]>([]);
  const [form, setForm] = useState({ mood: 3, energy: 3, stress: 3, notes: "" });
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      setEntries(await apiFetch<JournalEntry[]>("/api/v1/health/journal"));
    } catch {
      setEntries([]); // consent or load errors; parent panel shows consent state
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await mutate<JournalEntry>("/api/v1/health/journal", { method: "POST", json: form });
      setForm({ mood: 3, energy: 3, stress: 3, notes: "" });
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save.");
    }
  }

  return (
    <Card>
      <CardHeader title="Wellness journal" description="Private; encrypted at rest; restricted retrieval." />
      <CardBody className="space-y-4">
        <form className="grid gap-3 sm:grid-cols-4" onSubmit={(event) => void onSubmit(event)}>
          {(["mood", "energy", "stress"] as const).map((name) => (
            <div key={name}>
              <label className="label mb-1 block capitalize" htmlFor={`wellness-${name}`}>{name} (0-5)</label>
              <input id={`wellness-${name}`} className="input" type="number" min={0} max={5} value={form[name]} onChange={(e) => setForm((p) => ({ ...p, [name]: Number(e.target.value) }))} />
            </div>
          ))}
          <div className="sm:col-span-4">
            <label className="label mb-1 block" htmlFor="wellness-notes">Notes</label>
            <textarea id="wellness-notes" className="input min-h-20 w-full" value={form.notes} onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))} />
          </div>
          <div className="sm:col-span-4 flex items-center gap-3">
            <Button type="submit" size="sm">Save entry</Button>
            {error ? <p className="text-xs text-danger" role="alert">{error}</p> : null}
          </div>
        </form>
        {entries.length === 0 ? <p className="text-sm text-muted">No entries yet.</p> : (
          <ul className="space-y-2">
            {entries.slice(0, 10).map((entry) => (
              <li key={entry.id} className="rounded-lg border border-line px-3 py-2 text-xs">
                <span className="font-medium">{entry.entry_date}</span> · mood {entry.mood} · energy {entry.energy} · stress {entry.stress}
                {entry.notes ? <p className="mt-1 text-muted">{entry.notes}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}
