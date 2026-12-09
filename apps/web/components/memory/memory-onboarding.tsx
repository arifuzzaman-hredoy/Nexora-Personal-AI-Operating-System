"use client";

import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ApiRequestError } from "@/lib/api";
import { submitMemoryOnboarding } from "@/lib/memory";

const LIST_FIELDS = [
  { key: "skills", label: "Skills (one per line)", placeholder: "Linux administration\nDocker Compose" },
  { key: "projects", label: "Projects (one per line)", placeholder: "Nexora personal AI operating system" },
  { key: "goals", label: "Goals (one per line)", placeholder: "Become a job-ready junior DevOps engineer" },
  { key: "preferences", label: "Preferences (one per line)", placeholder: "Bangla explanations with English technical terms" },
] as const;

export default function MemoryOnboardingPanel({
  onImported,
}: {
  onImported?: () => void;
}) {
  const [profile, setProfile] = useState("");
  const [education, setEducation] = useState("");
  const [careerGoal, setCareerGoal] = useState("");
  const [lists, setLists] = useState<Record<string, string>>({
    skills: "",
    projects: "",
    goals: "",
    preferences: "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    const split = (value: string) =>
      value.split("\n").map((line) => line.trim()).filter(Boolean);
    try {
      const response = await submitMemoryOnboarding({
        profile: profile.trim() || undefined,
        education: education.trim() || undefined,
        career_goal: careerGoal.trim() || undefined,
        skills: split(lists.skills ?? ""),
        projects: split(lists.projects ?? ""),
        goals: split(lists.goals ?? ""),
        preferences: split(lists.preferences ?? ""),
      });
      setResult(
        `Imported ${response.created_count} confirmed memor${response.created_count === 1 ? "y" : "ies"}` +
          (response.skipped_duplicates.length
            ? `; skipped ${response.skipped_duplicates.length} duplicate(s): ${response.skipped_duplicates.join("; ")}`
            : "."),
      );
      onImported?.();
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Onboarding import failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Personal onboarding"
        description="Only what you write here is stored — nothing is inferred or seeded automatically."
      />
      <CardBody>
        <form onSubmit={onSubmit} className="space-y-3">
          <div>
            <label className="label" htmlFor="onboarding-profile">
              Profile (identity, background, preferences)
            </label>
            <textarea
              id="onboarding-profile"
              className="input w-full"
              rows={2}
              value={profile}
              onChange={(e) => setProfile(e.target.value)}
              placeholder="Write a statement you want NEXORA to remember about you…"
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="onboarding-education">
                Education
              </label>
              <textarea
                id="onboarding-education"
                className="input w-full"
                rows={2}
                value={education}
                onChange={(e) => setEducation(e.target.value)}
                placeholder="Institution, program, subjects…"
              />
            </div>
            <div>
              <label className="label" htmlFor="onboarding-career-goal">
                Career goal
              </label>
              <textarea
                id="onboarding-career-goal"
                className="input w-full"
                rows={2}
                value={careerGoal}
                onChange={(e) => setCareerGoal(e.target.value)}
                placeholder="Professional direction you are working toward…"
              />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {LIST_FIELDS.map((field) => (
              <div key={field.key}>
                <label className="label" htmlFor={`onboarding-${field.key}`}>
                  {field.label}
                </label>
                <textarea
                  id={`onboarding-${field.key}`}
                  className="input w-full"
                  rows={3}
                  value={lists[field.key]}
                  onChange={(e) => setLists((prev) => ({ ...prev, [field.key]: e.target.value }))}
                  placeholder={field.placeholder}
                />
              </div>
            ))}
          </div>
          {result ? (
            <div className="rounded-lg border border-ok-soft bg-ok-soft p-3 text-sm text-ok">{result}</div>
          ) : null}
          {error ? (
            <div className="rounded-lg border border-danger-soft bg-danger-soft p-3 text-sm text-danger">{error}</div>
          ) : null}
          <Button type="submit" size="sm" disabled={busy}>
            {busy ? "Importing…" : "Import my statements"}
          </Button>
        </form>
      </CardBody>
    </Card>
  );
}
