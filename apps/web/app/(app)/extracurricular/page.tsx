import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function ExtracurricularPage() {
  await requireSession();
  return (
    <SimplePage title="Extracurricular" description="Clubs, organizations, events, competitions, debates, volunteering, certifications, achievements, participation.">
      <ModuleDashboard title="Clubs" apiPath="/api/v1/extracurricular/clubs" titleField="name" fields={[{ name: "name", label: "Club", required: true }, { name: "role", label: "Role" }]} />
      <ModuleDashboard title="Organizations" apiPath="/api/v1/extracurricular/organizations" titleField="name" fields={[{ name: "name", label: "Organization", required: true }, { name: "role", label: "Role" }]} />
      <ModuleDashboard title="Events" apiPath="/api/v1/extracurricular/events" titleField="title" fields={[{ name: "title", label: "Event", required: true }, { name: "event_date", label: "When", type: "datetime", required: true }, { name: "hours", label: "Hours", type: "number" }]} />
      <ModuleDashboard title="Competitions" apiPath="/api/v1/extracurricular/competitions" titleField="name" fields={[{ name: "name", label: "Competition", required: true }, { name: "result", label: "Result" }, { name: "rank", label: "Rank" }]} />
      <ModuleDashboard title="Debates" apiPath="/api/v1/extracurricular/debates" titleField="title" fields={[{ name: "title", label: "Debate", required: true }, { name: "motion", label: "Motion", type: "textarea" }]} />
      <ModuleDashboard title="Volunteering" apiPath="/api/v1/extracurricular/volunteering" titleField="organization" fields={[{ name: "organization", label: "Organization", required: true }, { name: "hours", label: "Hours", type: "number" }]} />
      <ModuleDashboard title="Certifications" apiPath="/api/v1/skills/certifications" titleField="name" fields={[{ name: "name", label: "Certification", required: true }]} />
      <ModuleDashboard title="Achievements" apiPath="/api/v1/extracurricular/achievements" titleField="title" fields={[{ name: "title", label: "Achievement", required: true }]} />
      <ModuleDashboard title="Activities" apiPath="/api/v1/extracurricular/activities" titleField="name" fields={[{ name: "name", label: "Activity", required: true }, { name: "hours", label: "Hours", type: "number" }]} />
      <ModuleDashboard title="Participation history" apiPath="/api/v1/extracurricular/participation" titleField="title" fields={[{ name: "title", label: "Participation", required: true }]} />
      <ReportView title="Reports" path="/api/v1/analytics/extracurricular" params={{ period_days: "90" }} />
    </SimplePage>
  );
}
