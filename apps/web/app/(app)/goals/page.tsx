import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function GoalsPage() {
  await requireSession();
  return (
    <SimplePage title="Goals" description="Short/long-term, milestones, targets, progress, dependencies, strategic plans, reviews. Suggestions require approval.">
      <ModuleDashboard title="Goals" apiPath="/api/v1/goals" titleField="title" fields={[{ name: "title", label: "Goal", required: true }, { name: "description", label: "Description", type: "textarea" }, { name: "goal_type", label: "Type", type: "select", options: ["short_term", "long_term", "life", "strategic"] }, { name: "target_date", label: "Target date", type: "date" }, { name: "progress", label: "Progress", type: "number" }, { name: "priority", label: "Priority", type: "select", options: ["low", "medium", "high", "urgent"] }]} />
      <ModuleDashboard title="Milestones" apiPath="/api/v1/goals/milestones" titleField="title" fields={[{ name: "goal_id", label: "Goal ID" }, { name: "title", label: "Milestone", required: true }, { name: "target_date", label: "Target", type: "date" }]} />
      <ModuleDashboard title="Strategic plans" apiPath="/api/v1/goals/strategic-plans" titleField="title" fields={[{ name: "title", label: "Plan", required: true }, { name: "horizon", label: "Horizon", type: "select", options: ["monthly", "quarterly", "yearly", "multi_year"] }]} />
      <ModuleDashboard title="Goal reviews" apiPath="/api/v1/goals/reviews" titleField="goal_id" fields={[{ name: "goal_id", label: "Goal ID", required: true }, { name: "progress", label: "Progress", type: "number" }, { name: "notes", label: "Notes", type: "textarea" }]} />
      <div className="grid gap-4 lg:grid-cols-2">
        <ReportView title="Inconsistencies" path="/api/v1/goals/inconsistencies" />
        <ReportView title="Realistic next actions" path="/api/v1/goals/next-actions" />
        <ReportView title="Goal completion" path="/api/v1/analytics/goal-completion" params={{ period_days: "30" }} />
      </div>
    </SimplePage>
  );
}
