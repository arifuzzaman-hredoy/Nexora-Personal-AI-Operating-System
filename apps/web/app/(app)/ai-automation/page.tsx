import { SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function AiAutomationPage() {
  await requireSession();
  return (
    <SimplePage title="AI & Automation" description="Master orchestrator, capability registry, tools, workflows, templates, history, approvals, schedules, usage + cost + errors.">
      <div className="grid gap-4 lg:grid-cols-2">
        <ReportView title="Agent registry" path="/api/v1/ai-automation/agents" />
        <ReportView title="Capability registry" path="/api/v1/ai-automation/capabilities" />
        <ReportView title="Tool registry" path="/api/v1/ai-automation/tools" />
        <ReportView title="Workflows" path="/api/v1/ai-automation/workflows" />
        <ReportView title="Workflow templates" path="/api/v1/ai-automation/workflow-templates" />
        <ReportView title="Execution history" path="/api/v1/ai-automation/executions" params={{ limit: "30" }} />
        <ReportView title="Approval history" path="/api/v1/ai-automation/approvals" params={{ limit: "30" }} />
        <ReportView title="Schedules" path="/api/v1/ai-automation/schedules" />
        <ReportView title="Usage + cost" path="/api/v1/ai-automation/usage-cost" params={{ period_days: "30" }} />
        <ReportView title="Errors" path="/api/v1/ai-automation/errors" params={{ period_days: "30" }} />
      </div>
    </SimplePage>
  );
}
