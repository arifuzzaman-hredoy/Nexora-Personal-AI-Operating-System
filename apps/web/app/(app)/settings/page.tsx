import { redirect } from "next/navigation";

import { ApiUnreachable } from "@/components/api-unreachable";
import { AIEmbeddingsPanel } from "@/components/settings/ai-embeddings-panel";
import { AutonomyPanel } from "@/components/settings/autonomy-panel";
import { PreferencesForm } from "@/components/settings/preferences-form";
import { SecurityPanel } from "@/components/settings/security-panel";
import { SessionsPanel } from "@/components/settings/sessions-panel";
import { NotificationPreferences } from "@/components/notification-preferences";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import {
  getServerAIProviders,
  getServerEmbeddingConfig,
  getServerSession,
  getServerSessions,
  getServerSettings,
} from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  const [settingsResult, sessionsResult, sessionResult, providersResult, embeddingResult] =
    await Promise.all([
      getServerSettings(),
      getServerSessions(),
      getServerSession(),
      getServerAIProviders(),
      getServerEmbeddingConfig(),
    ]);

  if (!settingsResult.reachable) {
    return <ApiUnreachable />;
  }

  if (!settingsResult.data || !sessionResult.data) {
    redirect("/login");
  }

  const settings = settingsResult.data;
  const sessions = sessionsResult.data ?? [];
  const totpEnabled = sessionResult.data.user.totp_enabled;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Settings</h1>
        <p className="mt-1 text-sm text-muted">
          Preferences, operating mode, security, and sessions. Every change is audited.
        </p>
      </div>

      <Card>
        <CardHeader
          title="Preferences"
          description="Applied across the app. Times use your timezone."
        />
        <CardBody>
          <PreferencesForm initial={settings} elevated />
        </CardBody>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Autonomy" description="Stop and restart autonomous execution." />
          <CardBody>
            <AutonomyPanel paused={settings.autonomy_paused} totpEnabled={totpEnabled} />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Security" description="Password and second factor." />
          <CardBody>
            <SecurityPanel totpEnabled={totpEnabled} />
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="AI & Embeddings"
          description="Configure provider credentials and switch memory embedding models safely."
        />
        <CardBody>
          <AIEmbeddingsPanel
            initialProviders={providersResult.data ?? []}
            initialEmbedding={embeddingResult.data ?? null}
          />
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Notifications"
          description="Channels, quiet hours (UTC), deduplication and delivery history. External sends require opt-in plus configured credentials."
        />
        <CardBody>
          <NotificationPreferences />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Sessions" description="Devices currently signed in to this account." />
        <CardBody>
          <SessionsPanel sessions={sessions} />
        </CardBody>
      </Card>
    </div>
  );
}
