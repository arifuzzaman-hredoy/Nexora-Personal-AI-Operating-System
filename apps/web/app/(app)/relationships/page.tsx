import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";

export const dynamic = "force-dynamic";

export default async function RelationshipsPage() {
  await requireSession();
  return (
    <SimplePage title="Relationships" description="Contacts, dates, notes, reminders, events, commitments. Privacy protected; no private communications are read or sent.">
      <ModuleDashboard title="Contacts" apiPath="/api/v1/relationships/contacts" titleField="name" fields={[{ name: "name", label: "Name", required: true }, { name: "relationship_type", label: "Relationship" }, { name: "tags", label: "Tags", type: "list" }]} />
      <ModuleDashboard title="Important dates" apiPath="/api/v1/relationships/dates" titleField="title" fields={[{ name: "contact_id", label: "Contact ID" }, { name: "title", label: "Date title", required: true }, { name: "date", label: "Date", type: "date", required: true }, { name: "recurrence", label: "Recurrence", type: "select", options: ["none", "yearly", "monthly", "weekly"] }]} />
      <ModuleDashboard title="Relationship notes" apiPath="/api/v1/relationships/notes" titleField="title" fields={[{ name: "contact_id", label: "Contact ID" }, { name: "title", label: "Title", required: true }, { name: "content", label: "Note", type: "textarea" }]} />
      <ModuleDashboard title="Communication reminders" apiPath="/api/v1/relationships/reminders" titleField="title" fields={[{ name: "contact_id", label: "Contact ID" }, { name: "title", label: "Reminder", required: true }, { name: "remind_at", label: "Remind at", type: "datetime", required: true }]} />
      <ModuleDashboard title="Events" apiPath="/api/v1/relationships/events" titleField="title" fields={[{ name: "contact_id", label: "Contact ID" }, { name: "title", label: "Event", required: true }, { name: "event_date", label: "When", type: "datetime", required: true }]} />
      <ModuleDashboard title="Personal commitments" apiPath="/api/v1/relationships/commitments" titleField="title" fields={[{ name: "title", label: "Commitment", required: true }, { name: "due_at", label: "Due", type: "datetime" }]} />
    </SimplePage>
  );
}
