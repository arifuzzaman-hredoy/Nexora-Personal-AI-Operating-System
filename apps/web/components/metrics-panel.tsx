"use client";

import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";

export function MetricsPanel() {
  const [text, setText] = useState<string | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "disabled" | "error">("loading");

  const load = useCallback(async () => {
    setState("loading");
    try {
      const response = await fetch("/api/v1/system/metrics", { credentials: "include", cache: "no-store" });
      const body = await response.text();
      if (response.status === 501) {
        setText(body.trim());
        setState("disabled");
      } else if (response.ok) {
        setText(body);
        setState("ok");
      } else {
        setText(`Metrics request failed (HTTP ${response.status}).`);
        setState("error");
      }
    } catch {
      setText("Metrics endpoint unreachable.");
      setState("error");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted">
          Prometheus text format. Owner-authenticated; enable with <code className="rounded bg-elevated px-1">ENABLE_METRICS=true</code> on the API.
        </p>
        <Button size="sm" variant="secondary" onClick={() => void load()} disabled={state === "loading"}>
          {state === "loading" ? "Loading…" : "Refresh"}
        </Button>
      </div>
      {state === "disabled" ? (
        <p className="rounded-lg bg-elevated px-3 py-2 text-xs text-muted">{text} Metrics are off by default — no numbers are fabricated.</p>
      ) : state === "error" ? (
        <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger">{text}</p>
      ) : (
        <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-elevated p-3 font-mono text-[11px] text-muted">
          {text ?? "Loading metrics…"}
        </pre>
      )}
    </div>
  );
}
