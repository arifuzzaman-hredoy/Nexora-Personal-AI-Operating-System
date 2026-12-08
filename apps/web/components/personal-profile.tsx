"use client";

import { useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

interface Profile {
  full_name?: string;
  preferred_name?: string;
  bio?: string;
  location?: string;
  occupation?: string;
  website?: string;
  [key: string]: unknown;
}

export function PersonalProfileForm() {
  const [form, setForm] = useState<Profile>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<Profile>("/api/v1/personal/profile")
      .then(setForm)
      .catch(() => setError("Could not load profile."))
      .finally(() => setLoading(false));
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await mutate<Profile>("/api/v1/personal/profile", { method: "PATCH", json: form });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  }

  const set = (name: string, value: string) => setForm((prev) => ({ ...prev, [name]: value }));

  return (
    <Card>
      <CardHeader title="Personal profile" description="Your recorded profile. Sensitive details are protected." />
      <CardBody>
        {loading ? <p className="text-sm text-muted">Loading…</p> : null}
        <form className="grid gap-4 sm:grid-cols-2" onSubmit={(event) => void onSubmit(event)}>
          {([
            ["full_name", "Full name"],
            ["preferred_name", "Preferred name"],
            ["occupation", "Occupation"],
            ["location", "Location"],
            ["website", "Website"],
          ] as [string, string][]).map(([name, label]) => (
            <div key={name}>
              <label htmlFor={`profile-${name}`} className="label mb-1 block">{label}</label>
              <input id={`profile-${name}`} className="input w-full" value={String(form[name] ?? "")} onChange={(e) => set(name, e.target.value)} maxLength={300} />
            </div>
          ))}
          <div className="sm:col-span-2">
            <label htmlFor="profile-bio" className="label mb-1 block">Bio</label>
            <textarea id="profile-bio" className="input min-h-24 w-full" value={String(form.bio ?? "")} onChange={(e) => set("bio", e.target.value)} maxLength={4000} />
          </div>
          <div className="sm:col-span-2 flex items-center gap-3">
            <Button type="submit" disabled={saving}>{saving ? "Saving…" : "Save profile"}</Button>
            {error ? <p className="text-xs text-danger" role="alert">{error}</p> : null}
          </div>
        </form>
      </CardBody>
    </Card>
  );
}
