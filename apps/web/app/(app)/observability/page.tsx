import { redirect } from "next/navigation";

import { ApiUnreachable } from "@/components/api-unreachable";
import { MetricsPanel } from "@/components/metrics-panel";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader, Stat } from "@/components/ui/card";
import { getServerFreePolicy, getServerReadiness, getServerSession, getServerUsage } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function ObservabilityPage() {
  const [session, readiness, usage, policy] = await Promise.all([
    getServerSession(),
    getServerReadiness(),
    getServerUsage(),
    getServerFreePolicy(),
  ]);

  if (!readiness.reachable) return <ApiUnreachable />;
  if (!session.data) redirect("/login");

  const ready = readiness.data;
  const today = usage.data?.today;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Observability</h1>
        <p className="mt-1 text-sm text-muted">
          Release readiness, AI usage/cost, free-quota posture and Prometheus metrics — all from the central backend.
        </p>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Readiness"
            description="Database, pgvector and migration head must all be healthy."
            action={<Badge tone={ready?.ready ? "ok" : "danger"}>{ready?.ready ? "READY" : "NOT READY"}</Badge>}
          />
          <CardBody className="space-y-2 text-sm">
            {ready ? (
              <>
                <div className="flex flex-wrap gap-4">
                  <Stat label="Environment" value={ready.environment} />
                  <Stat label="Database" value={ready.database_primary} hint={ready.neon_configured ? "Neon host configured" : "local host (Neon pending sign-in)"} />
                  <Stat label="Migration" value={ready.migration_version ?? "unknown"} hint={ready.expected_head ? `head: ${ready.expected_head}` : undefined} />
                  <Stat label="Uptime (s)" value={Math.round(ready.uptime_seconds).toLocaleString()} />
                </div>
                <ul className="space-y-1 text-xs">
                  {Object.entries(ready.dependencies).map(([name, dep]) => (
                    <li key={name} className="flex items-center gap-2">
                      <Badge tone={dep.status === "ok" ? "ok" : "danger"}>{dep.status}</Badge>
                      <span className="font-mono">{name}</span>
                      <span className="text-muted">{dep.detail ?? ""}</span>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="text-xs text-muted">Readiness endpoint returned no data (see health below).</p>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="AI usage & free policy" description="Calls, tokens and spend today; paid spend stays locked under free-only." />
          <CardBody className="space-y-2 text-sm">
            <div className="flex flex-wrap gap-4">
              <Stat label="Calls today" value={today?.calls ?? 0} />
              <Stat label="Tokens today" value={today ? (today.prompt_tokens + today.completion_tokens).toLocaleString() : 0} />
              <Stat label="Cost today ($)" value={today ? today.cost_usd.toFixed(4) : "0.0000"} />
              <Stat label="Free-only" value={policy.data?.free_only ? "ON" : "OFF"} />
            </div>
            <p className="text-[11px] text-muted">
              Routable models: {policy.data?.routable_models.length ? policy.data.routable_models.join(", ") : "none yet — verify a free key in AI Models or install a local model."}
            </p>
            <p className="text-[11px] text-muted">
              Budgets: daily ${usage.data?.daily_budget_usd.toFixed(2) ?? "—"} · per-run ${usage.data?.run_budget_usd.toFixed(2) ?? "—"}.
              Structured JSON logs with request IDs are emitted by the API to stdout (journal/Docker logs).
            </p>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Metrics" description="Request counters + dependency gauges. Disabled by default (honest 501, no fabricated series)." />
        <CardBody>
          <MetricsPanel />
        </CardBody>
      </Card>
    </div>
  );
}
