import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";
import { HealthConsentPanel } from "@/components/health-consent";
import { WellnessJournal } from "@/components/wellness-journal";

export const dynamic = "force-dynamic";

export default async function HealthFitnessPage() {
  await requireSession();
  return (
    <SimplePage title="Health & Fitness" description="Highly sensitive. Explicit consent. No medical conclusions. Nothing shared across domains.">
      <HealthConsentPanel />
      <ModuleDashboard title="Fitness goals" apiPath="/api/v1/health/fitness-goals" titleField="title" fields={[{ name: "title", label: "Goal", required: true }, { name: "metric", label: "Metric" }, { name: "target_value", label: "Target", type: "number" }, { name: "current_value", label: "Current", type: "number" }, { name: "unit", label: "Unit" }]} />
      <ModuleDashboard title="Exercise" apiPath="/api/v1/health/exercise" titleField="name" fields={[{ name: "name", label: "Exercise", required: true }, { name: "exercise_type", label: "Type" }, { name: "duration_minutes", label: "Minutes", type: "number" }, { name: "distance", label: "Distance", type: "number" }]} />
      <ModuleDashboard title="Workout schedule" apiPath="/api/v1/health/schedules" titleField="name" fields={[{ name: "name", label: "Workout", required: true }, { name: "day_of_week", label: "Day (0=Mon)", type: "number" }, { name: "scheduled_at", label: "Time", placeholder: "07:00:00" }]} />
      <ModuleDashboard title="Activity tracking" apiPath="/api/v1/health/activity" titleField="activity_type" fields={[{ name: "activity_type", label: "Activity" }, { name: "steps", label: "Steps", type: "number" }, { name: "duration_minutes", label: "Minutes", type: "number" }]} />
      <ModuleDashboard title="Sleep" apiPath="/api/v1/health/sleep" titleField="sleep_start" fields={[{ name: "sleep_start", label: "Sleep start", type: "datetime", required: true }, { name: "sleep_end", label: "Sleep end", type: "datetime", required: true }, { name: "quality", label: "Quality (0-5)", type: "number" }]} />
      <ModuleDashboard title="Nutrition" apiPath="/api/v1/health/nutrition" titleField="meal" fields={[{ name: "meal", label: "Meal" }, { name: "calories", label: "Calories", type: "number" }, { name: "protein_g", label: "Protein (g)", type: "number" }]} />
      <ModuleDashboard title="Water" apiPath="/api/v1/health/water" titleField="amount_ml" fields={[{ name: "amount_ml", label: "Amount (ml)", type: "number" }]} />
      <WellnessJournal />
      <ReportView title="Progress reports" path="/api/v1/health/summary" params={{ days: "7" }} />
      <ReportView title="Fitness analytics" path="/api/v1/analytics/fitness-summary" params={{ period_days: "7" }} />
    </SimplePage>
  );
}
