import Link from "next/link";
import { redirect } from "next/navigation";

import { ArrowRight, ClipboardCheck, MessageSquare, Sparkles } from "lucide-react";

import { ActivityTimeline } from "@/components/activity-timeline";
import { AutonomyControl } from "@/components/autonomy-control";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader, Stat } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { getServerHealth, getServerSession, serverGet } from "@/lib/server";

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
  const [{ data: session }, healthResult, approvalsResult] = await Promise.all([
    getServerSession(),
    getServerHealth(),
    serverGet<unknown[]>("/api/v1/approvals"),
  ]);
  const pendingApprovals = Array.isArray(approvalsResult.data)
    ? approvalsResult.data.length
    : 0;

  if (!session) {
    redirect("/login");
  }

  const health = healthResult.data;
  const db = health?.dependencies.database;
  const vector = health?.dependencies.pgvector;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Good to see you, ${session.user.display_name}`}
        subtitle={new Date().toLocaleDateString(undefined, {
          weekday: "long",
          year: "numeric",
          month: "long",
          day: "numeric",
        })}
        badge={
          <Badge tone={session.autonomy_paused ? "warn" : "ok"}>
            {session.autonomy_paused ? "Autonomy paused" : `Mode: ${session.mode}`}
          </Badge>
        }
      />

      <div className="grid gap-4 lg:grid-cols-12">
        <Card className="h-full lg:col-span-8">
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

        <Card className="h-full lg:col-span-4">
          <CardHeader title="Autonomy" description="The emergency stop is always available." />
          <CardBody className="space-y-3">
            <p className="text-sm text-muted">{MODE_COPY[session.mode]}</p>
            <AutonomyControl paused={session.autonomy_paused} />
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        {[
          {
            href: "/jarvis",
            label: "Jarvis HUD",
            hint: "Voice-first command deck",
            Icon: Sparkles,
            badge: null as string | null,
          },
          {
            href: "/chat",
            label: "Chat",
            hint: "Plan and act with approvals",
            Icon: MessageSquare,
            badge: null as string | null,
          },
          {
            href: "/approvals",
            label: "Pending approvals",
            hint: "Review proposed actions",
            Icon: ClipboardCheck,
            badge:
              pendingApprovals > 0 ? `${pendingApprovals} waiting` : null,
          },
        ].map(({ href, label, hint, Icon, badge }) => (
          <Link key={href} href={href} className="card group block h-full p-4 transition-colors hover:bg-elevated">
            <span className="flex items-center justify-between">
              <span className="flex items-center gap-2 text-sm font-semibold">
                <Icon size={17} aria-hidden="true" className="text-accent" />
                {label}
              </span>
              <ArrowRight
                size={15}
                aria-hidden="true"
                className="text-muted transition-transform group-hover:translate-x-0.5"
              />
            </span>
            <span className="mt-1.5 block text-xs text-muted">{hint}</span>
            {badge ? (
              <span className="mt-2 inline-block">
                <Badge tone="warn">{badge}</Badge>
              </span>
            ) : null}
          </Link>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        <Card className="h-full lg:order-2 lg:col-span-5">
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

        <Card className="h-full lg:order-1 lg:col-span-7 lg:row-span-2">
          <CardHeader title="Activity timeline" description="Unified activity across modules." />
          <CardBody>
            <ActivityTimeline />
          </CardBody>
        </Card>

        <Card className="h-full lg:order-3 lg:col-span-5">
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
