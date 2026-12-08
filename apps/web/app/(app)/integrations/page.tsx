import { SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { IntegrationManagement } from "@/components/integration-management";

export const dynamic = "force-dynamic";

export default async function IntegrationsPage() {
  await requireSession();
  return (
    <SimplePage title="Integrations" description="Google Calendar, Gmail, Drive, GitHub, LinkedIn, Cloudflare, AWS, Vercel, Telegram. Read-only first; writes need approval; mock + live-pending status is honest.">
      <IntegrationManagement />
    </SimplePage>
  );
}
