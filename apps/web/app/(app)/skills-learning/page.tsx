import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function SkillsLearningPage() {
  await requireSession();
  return (
    <SimplePage title="Skills & Learning" description="Skills, roadmaps, resources, certifications, projects, sessions, assessments, goals, progress.">
      <ModuleDashboard title="Skill categories" apiPath="/api/v1/skills/categories" titleField="name" fields={[{ name: "name", label: "Category", required: true }]} />
      <ModuleDashboard title="Skills" apiPath="/api/v1/skills" titleField="name" fields={[{ name: "name", label: "Skill", required: true }, { name: "proficiency", label: "Proficiency (0-5)", type: "number" }, { name: "target_proficiency", label: "Target", type: "number" }]} />
      <ModuleDashboard title="Learning roadmaps" apiPath="/api/v1/skills/roadmaps" titleField="title" fields={[{ name: "title", label: "Roadmap", required: true }, { name: "target_date", label: "Target date", type: "date" }, { name: "progress", label: "Progress", type: "number" }]} />
      <ModuleDashboard title="Courses & tutorials" apiPath="/api/v1/skills/resources" titleField="title" fields={[{ name: "title", label: "Resource", required: true }, { name: "resource_type", label: "Type", type: "select", options: ["course", "tutorial", "book", "article", "video", "practice"] }, { name: "provider", label: "Provider" }, { name: "url", label: "URL" }, { name: "progress", label: "Progress", type: "number" }]} />
      <ModuleDashboard title="Certifications" apiPath="/api/v1/skills/certifications" titleField="name" fields={[{ name: "name", label: "Certification", required: true }, { name: "issuer", label: "Issuer" }, { name: "issued_on", label: "Issued", type: "date" }, { name: "expires_on", label: "Expires", type: "date" }]} />
      <ModuleDashboard title="Practical projects" apiPath="/api/v1/skills/projects" titleField="name" fields={[{ name: "name", label: "Project", required: true }, { name: "hours_spent", label: "Hours", type: "number" }, { name: "repo_url", label: "Repo URL" }]} />
      <ModuleDashboard title="Learning sessions" apiPath="/api/v1/skills/sessions" titleField="started_at" fields={[{ name: "duration_minutes", label: "Minutes", type: "number" }, { name: "notes", label: "Notes", type: "textarea" }]} />
      <ModuleDashboard title="Skill assessments" apiPath="/api/v1/skills/assessments" titleField="title" fields={[{ name: "title", label: "Assessment", required: true }, { name: "score", label: "Score", type: "number" }, { name: "max_score", label: "Max", type: "number" }]} />
      <ModuleDashboard title="Learning goals" apiPath="/api/v1/skills/goals" titleField="title" fields={[{ name: "title", label: "Goal", required: true }, { name: "target_value", label: "Target", type: "number" }, { name: "current_value", label: "Current", type: "number" }]} />
      <div className="grid gap-4 lg:grid-cols-2">
        <ReportView title="Overview" path="/api/v1/skills/overview" />
        <ReportView title="Skill gaps" path="/api/v1/skills/gaps" />
        <ReportView title="Recommended next steps" path="/api/v1/skills/recommend-next" />
        <ReportView title="Practical progress" path="/api/v1/skills/practical-progress" />
        <ReportView title="Learning progress" path="/api/v1/analytics/learning-progress" params={{ period_days: "30" }} />
      </div>
    </SimplePage>
  );
}
