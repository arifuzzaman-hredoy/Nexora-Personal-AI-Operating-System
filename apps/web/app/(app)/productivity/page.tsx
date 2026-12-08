import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function ProductivityPage() {
  await requireSession();
  return (
    <SimplePage title="Productivity" description="Tasks, subtasks, projects, deadlines, recurrence, plans, reminders, habits, progress.">
      <ModuleDashboard
        title="Tasks"
        apiPath="/api/v1/productivity/tasks"
        titleField="title"
        subtitleFields={["priority", "deadline", "progress"]}
        fields={[
          { name: "title", label: "Title", required: true },
          { name: "description", label: "Description", type: "textarea" },
          { name: "priority", label: "Priority", type: "select", options: ["low", "medium", "high", "urgent"] },
          { name: "deadline", label: "Deadline", type: "datetime" },
          { name: "recurrence", label: "Recurrence", type: "select", options: ["none", "daily", "weekly", "monthly"] },
          { name: "estimated_minutes", label: "Estimated minutes", type: "number" },
          { name: "tags", label: "Tags", type: "list" },
        ]}
      />
      <ModuleDashboard title="Reminders" apiPath="/api/v1/productivity/reminders" titleField="title" fields={[{ name: "title", label: "Title", required: true }, { name: "remind_at", label: "Remind at", type: "datetime", required: true }, { name: "repeat", label: "Repeat", type: "select", options: ["none", "daily", "weekly", "monthly"] }]} />
      <ModuleDashboard title="Habits" apiPath="/api/v1/productivity/habits" titleField="name" fields={[{ name: "name", label: "Habit", required: true }, { name: "frequency", label: "Frequency", type: "select", options: ["daily", "weekly"] }, { name: "target_per_period", label: "Target per period", type: "number" }]} />
      <ModuleDashboard title="Plans" apiPath="/api/v1/productivity/plans" titleField="title" fields={[{ name: "plan_type", label: "Plan type", type: "select", options: ["daily", "weekly"] }, { name: "title", label: "Title" }, { name: "plan_date", label: "Date", type: "date" }]} />
      <ModuleDashboard title="Projects" apiPath="/api/v1/projects" titleField="name" fields={[{ name: "name", label: "Name", required: true }]} />
      <div className="grid gap-4 lg:grid-cols-2">
        <ReportView title="Today" path="/api/v1/productivity/today" />
        <ReportView title="Overdue" path="/api/v1/productivity/overdue" />
        <ReportView title="Upcoming deadlines" path="/api/v1/productivity/upcoming" params={{ days: "7" }} />
        <ReportView title="Weekly productivity" path="/api/v1/productivity/reports/weekly" />
        <ReportView title="Completion statistics" path="/api/v1/productivity/stats" params={{ days: "30" }} />
      </div>
    </SimplePage>
  );
}
