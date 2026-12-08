import { redirect } from "next/navigation";

import { AiModelsPanel } from "@/components/ai-models";
import { ApiUnreachable } from "@/components/api-unreachable";
import {
  getServerAgentModels,
  getServerAIProviders,
  getServerFreePolicy,
  getServerModels,
  getServerSession,
} from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function AiModelsPage() {
  const [session, providers, models, policy, assignments] = await Promise.all([
    getServerSession(),
    getServerAIProviders(),
    getServerModels(),
    getServerFreePolicy(),
    getServerAgentModels(),
  ]);

  if (!providers.reachable) return <ApiUnreachable />;
  if (!session.data) redirect("/login");

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">AI Models &amp; Providers</h1>
        <p className="mt-1 text-sm text-muted">
          Free-first model ecosystem. Paid providers stay locked unless you explicitly opt in —
          there is no automatic paid fallback, ever.
        </p>
      </div>
      <AiModelsPanel
        initialProviders={providers.data ?? []}
        initialModels={models.data ?? []}
        initialPolicy={policy.data}
        initialAssignments={assignments.data ?? []}
      />
    </div>
  );
}
