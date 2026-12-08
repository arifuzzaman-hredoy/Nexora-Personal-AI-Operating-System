import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";
import { CareerProfileForm } from "@/components/career-profile";

export const dynamic = "force-dynamic";

export default async function CareerPage() {
  await requireSession();
  return (
    <SimplePage title="Career" description="Profile, resumes, applications, interviews, requirements, goals, portfolio, networking. No applications or messages are sent without approval.">
      <CareerProfileForm />
      <ModuleDashboard title="Resume versions" apiPath="/api/v1/career/resumes" titleField="title" fields={[{ name: "version", label: "Version", type: "number" }, { name: "title", label: "Title" }, { name: "content", label: "Content", type: "textarea" }, { name: "target_role", label: "Target role" }]} />
      <ModuleDashboard title="Companies" apiPath="/api/v1/career/companies" titleField="name" fields={[{ name: "name", label: "Company", required: true }, { name: "industry", label: "Industry" }, { name: "website", label: "Website" }]} />
      <ModuleDashboard title="Job descriptions" apiPath="/api/v1/career/job-descriptions" titleField="title" fields={[{ name: "title", label: "Role", required: true }, { name: "content", label: "Description", type: "textarea" }, { name: "requirements", label: "Requirements (comma separated)", type: "list" }]} />
      <ModuleDashboard title="Applications" apiPath="/api/v1/career/applications" titleField="title" fields={[{ name: "title", label: "Role", required: true }, { name: "status", label: "Status", type: "select", options: ["saved", "applied", "screening", "interview", "offer", "rejected", "withdrawn"] }, { name: "deadline", label: "Deadline", type: "datetime" }]} />
      <ModuleDashboard title="Interviews" apiPath="/api/v1/career/interviews" titleField="title" fields={[{ name: "title", label: "Interview", required: true }, { name: "scheduled_at", label: "When", type: "datetime", required: true }, { name: "interview_type", label: "Type", type: "select", options: ["screening", "technical", "behavioral", "final"] }]} />
      <ModuleDashboard title="Interview preparation" apiPath="/api/v1/career/interview-preparation" titleField="interview_id" fields={[{ name: "questions", label: "Questions (comma separated)", type: "list" }, { name: "checklist", label: "Checklist (comma separated)", type: "list" }]} />
      <ModuleDashboard title="Certifications" apiPath="/api/v1/skills/certifications" titleField="name" fields={[{ name: "name", label: "Certification", required: true }, { name: "issuer", label: "Issuer" }]} />
      <ModuleDashboard title="Career goals" apiPath="/api/v1/career/goals" titleField="title" fields={[{ name: "title", label: "Goal", required: true }, { name: "progress", label: "Progress", type: "number" }, { name: "target_date", label: "Target", type: "date" }]} />
      <ModuleDashboard title="Portfolio" apiPath="/api/v1/career/portfolio" titleField="title" fields={[{ name: "title", label: "Project", required: true }, { name: "url", label: "URL" }, { name: "repo_url", label: "Repo URL" }, { name: "featured", label: "Featured", type: "boolean" }]} />
      <ModuleDashboard title="Professional networking" apiPath="/api/v1/career/networking" titleField="name" fields={[{ name: "name", label: "Name", required: true }, { name: "company", label: "Company" }, { name: "role", label: "Role" }, { name: "next_followup", label: "Next follow-up", type: "date" }]} />
      <div className="grid gap-4 lg:grid-cols-2">
        <ReportView title="Application tracking" path="/api/v1/career/applications/summary" />
        <ReportView title="Career progress" path="/api/v1/career/progress" />
        <ReportView title="Career analytics" path="/api/v1/analytics/career-progress" params={{ period_days: "30" }} />
      </div>
    </SimplePage>
  );
}
