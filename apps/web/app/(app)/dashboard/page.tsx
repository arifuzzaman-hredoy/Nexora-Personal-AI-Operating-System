import Link from "next/link";
import { redirect } from "next/navigation";

import { AutonomyControl } from "@/components/autonomy-control";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader, Stat } from "@/components/ui/card";
import { getServerHealth, getServerSession } from "@/lib/server";

export const dynamic = "force-dynamic";

function formatUptime(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.round((seconds % 3600) / 60);
  return `${hours}h ${minutes}m`;
}

const MODE_COPY: Record<string, string> = {
  manual: "Observes, analyzes, and proposes. Nothing runs without you.",
  assisted: "Prepares actions and asks for a single confirmation before running.",
  autonomous: "Handles routine, reversible work inside the limits you grant.",
};

export default async function DashboardPage() {
  const [{ data: session }, healthResult] = await Promise.all([
    getServerSession(),
    getServerHealth(),
  ]);

  if (!session) {
    redirect("/login");
  }

  const health = healthResult.data;
  const db = health?.dependencies.database;
  const vector = health?.dependencies.pgvector;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">
            Good to see you, {session.user.display_name}
          </h1>
          <p className="mt-1 text-sm text-muted">
            {new Date().toLocaleDateString(undefined, {
              weekday: "long",
              year: "numeric",
              month: "long",
              day: "numeric",
            })}
          </p>
        </div>
        <Badge tone={session.autonomy_paused ? "warn" : "ok"}>
          {session.autonomy_paused ? "Autonomy paused" : `Mode: ${session.mode}`}
        </Badge>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="System health"
            description="Live status of the services NEXORA depends on."
            action={
              <Badge tone={health?.status === "ok" ? "ok" : "warn"}>
                {health ? health.status : "unreachable"}
              </Badge>
            }
          />
          <CardBody>
            <div className="grid gap-6 sm:grid-cols-3">
              <Stat
                label="Database"
                value={db?.status === "ok" ? "Connected" : "Unavailable"}
                hint={db?.detail ?? "No detail"}
              />
              <Stat
                label="pgvector"
                value={vector?.status === "ok" ? "Ready" : "Missing"}
                hint={vector?.detail ?? "Extension not installed"}
              />
              <Stat
                label="Uptime"
                value={health ? formatUptime(health.uptime_seconds) : "—"}
                hint={health ? `v${health.version} · ${health.environment}` : "No response"}
              />
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Autonomy" description="The emergency stop is always available." />
          <CardBody className="space-y-3">
            <p className="text-sm text-muted">{MODE_COPY[session.mode]}</p>
            <AutonomyControl paused={session.autonomy_paused} />
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader title="Identity" description="The single owner account." />
          <CardBody className="space-y-3 text-sm">
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted">Email</span>
              <span className="truncate font-medium" title={session.user.email}>
                {session.user.email}
              </span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted">Role</span>
              <span className="font-medium capitalize">{session.user.role}</span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted">Two-factor</span>
              <Badge tone={session.user.totp_enabled ? "ok" : "neutral"}>
                {session.user.totp_enabled ? "Enabled" : "Not enabled"}
              </Badge>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted">Session ends</span>
              <span className="font-medium">
                {new Date(session.session_expires_at).toLocaleDateString()}
              </span>
            </div>
            <Link
              href="/settings"
              className="inline-block pt-1 text-xs font-medium text-accent underline-offset-2 hover:underline"
            >
              Manage security →
            </Link>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Now available" description="The foundation is ready for intelligence." />
          <CardBody>
            <ol className="space-y-3 text-sm">
              <li className="flex gap-3">
                <span className="mt-0.5 text-xs font-semibold text-accent">03</span>
                <span>
                  <span className="font-medium">Intelligence core</span>
                  <span className="block text-xs text-muted">
                    Model routing, budgets, structured outputs, and approvals.
                  </span>
                  <Link
                    href="/chat"
                    className="mt-1 inline-block text-xs font-medium text-accent underline-offset-2 hover:underline"
                  >
                    Open chat →
                  </Link>
                </span>
              </li>
              <li className="flex gap-3 opacity-70">
                <span className="mt-0.5 text-xs font-semibold text-accent">04</span>
                <span>
                  <span className="font-medium">Memory</span>
                  <span className="block text-xs text-muted">
                    Provenance-first recall on pgvector.
                  </span>
                </span>
              </li>
              <li className="flex gap-3 opacity-50">
                <span className="mt-0.5 text-xs font-semibold text-accent">05</span>
                <span>
                  <span className="font-medium">Capability packs</span>
                  <span className="block text-xs text-muted">
                    Twenty declarative domains, one orchestrator.
                  </span>
                </span>
              </li>
            </ol>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Safety posture" description="Defaults that stay on." />
          <CardBody>
            <ul className="space-y-2 text-sm text-muted">
              <li>• Append-only audit log with a hash chain</li>
              <li>• CSRF token on every state change</li>
              <li>• Per-IP rate limiting on authentication</li>
              <li>• Argon2id password hashing</li>
              <li>• Health and finance data stay local</li>
            </ul>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
