import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { PersonalProfileForm } from "@/components/personal-profile";

export const dynamic = "force-dynamic";

export default async function PersonalPage() {
  await requireSession();
  return (
    <SimplePage title="Personal" description="Profile, preferences, dates, activities, records, notes, and life events.">
      <PersonalProfileForm />
      <ModuleDashboard
        title="Personal information"
        apiPath="/api/v1/personal/information"
        titleField="key"
        subtitleFields={["value", "category", "sensitivity"]}
        fields={[
          { name: "key", label: "Key", required: true },
          { name: "value", label: "Value", type: "textarea" },
          { name: "category", label: "Category" },
          { name: "sensitivity", label: "Sensitivity", type: "select", options: ["normal", "private", "sensitive"] },
        ]}
      />
      <ModuleDashboard
        title="Personal preferences"
        apiPath="/api/v1/personal/preferences"
        titleField="key"
        fields={[{ name: "key", label: "Preference key", required: true }, { name: "value", label: "Value" }]}
      />
      <ModuleDashboard
        title="Important dates"
        apiPath="/api/v1/personal/dates"
        titleField="title"
        fields={[{ name: "title", label: "Title", required: true }, { name: "date", label: "Date", type: "date", required: true }, { name: "recurrence", label: "Recurrence", type: "select", options: ["none", "yearly", "monthly", "weekly"] }]}
      />
      <ModuleDashboard title="Daily activities" apiPath="/api/v1/personal/activities" titleField="title" fields={[{ name: "title", label: "Activity", required: true }, { name: "duration_minutes", label: "Minutes", type: "number" }, { name: "category", label: "Category" }]} />
      <ModuleDashboard title="Personal records" apiPath="/api/v1/personal/records" titleField="title" fields={[{ name: "title", label: "Title", required: true }, { name: "record_type", label: "Type" }, { name: "content", label: "Content", type: "textarea" }]} />
      <ModuleDashboard title="Personal notes" apiPath="/api/v1/personal/notes" titleField="title" fields={[{ name: "title", label: "Title", required: true }, { name: "content", label: "Note", type: "textarea" }, { name: "tags", label: "Tags (comma separated)", type: "list" }]} />
      <ModuleDashboard title="Life events" apiPath="/api/v1/personal/events" titleField="title" fields={[{ name: "title", label: "Title", required: true }, { name: "event_date", label: "Date & time", type: "datetime", required: true }, { name: "category", label: "Category" }]} />
    </SimplePage>
  );
}
