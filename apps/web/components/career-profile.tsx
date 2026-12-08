"use client";

import { useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

type Profile = Record<string, string | number | string[] | null | undefined>;

export function CareerProfileForm() {
  const [form, setForm] = useState<Profile>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<Profile>("/api/v1/career/profile").then(setForm).catch(() => setError("Could not load career profile."));
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await mutate<Profile>("/api/v1/career/profile", { method: "PATCH", json: form });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save.");
    } finally {
      setSaving(false);
    }
  }

  const value = (name: string) => String(form[name] ?? "");
  const set = (name: string, v: string) => setForm((prev) => ({ ...prev, [name]: v }));

  return (
    <Card>
      <CardHeader title="Career profile" />
      <CardBody>
        <form className="grid gap-4 sm:grid-cols-2" onSubmit={(event) => void onSubmit(event)}>
          {([["headline", "Headline"], ["current_role", "Current role"], ["current_company", "Current company"], ["industry", "Industry"], ["location", "Location"], ["website", "Website"], ["github_url", "GitHub URL"], ["linkedin_url", "LinkedIn URL"]] as [string, string][]).map(([name, label]) => (
            <div key={name}>
              <label className="label mb-1 block" htmlFor={`career-${name}`}>{label}</label>
              <input id={`career-${name}`} className="input w-full" value={value(name)} onChange={(e) => set(name, e.target.value)} />
            </div>
          ))}
          <div className="sm:col-span-2">
            <label className="label mb-1 block" htmlFor="career-summary">Summary</label>
            <textarea id="career-summary" className="input min-h-24 w-full" value={value("summary")} onChange={(e) => set("summary", e.target.value)} />
          </div>
          <div className="sm:col-span-2 flex items-center gap-3">
            <Button type="submit" disabled={saving}>{saving ? "Saving…" : "Save career profile"}</Button>
            {error ? <p className="text-xs text-danger" role="alert">{error}</p> : null}
          </div>
        </form>
      </CardBody>
    </Card>
  );
}
