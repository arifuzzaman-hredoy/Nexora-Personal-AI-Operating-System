import { SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { WorkflowMonitor } from "@/components/workflow-monitor";

export const dynamic = "force-dynamic";

export default async function WorkflowsPage() {
  await requireSession();
  return (
    <SimplePage title="Workflows" description="Definitions, dependencies, conditions, retries, timeouts, approval checkpoints, history, cancellation, scheduling, proactive suggestions.">
      <WorkflowMonitor />
    </SimplePage>
  );
}
