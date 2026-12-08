"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { mutate } from "@/lib/client";
import type { SettingsResponse } from "@/lib/types";

export function AutonomyControl({ paused }: { paused: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function pause() {
    setBusy(true);
    setError(null);
    try {
      await mutate<SettingsResponse>("/api/v1/settings/autonomy/pause", { method: "POST" });
      router.refresh();
    } catch {
      setError("Could not pause autonomy. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <Button
        variant={paused ? "secondary" : "danger"}
        size="sm"
        onClick={pause}
        disabled={busy || paused}
      >
        {paused ? "Autonomy is paused" : busy ? "Pausing…" : "Pause all autonomy"}
      </Button>
      <p className="text-[11px] text-muted">
        {paused
          ? "Resume from Settings, which requires re-authentication."
          : "Stops every autonomous action immediately. Resuming requires your password."}
      </p>
      {error ? <p className="text-[11px] text-danger">{error}</p> : null}
    </div>
  );
}
