import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function ProjectsPage() {
  await requireSession();
  return (
    <SimplePage title="Projects" description="Registry, repository, milestones, tasks, issues, branches, releases, docs, assignments, progress, deployments. No remote changes.">
      <ModuleDashboard title="Project registry" apiPath="/api/v1/projects" titleField="name" fields={[{ name: "name", label: "Name", required: true }, { name: "description", label: "Description", type: "textarea" }, { name: "repository_url", label: "Repository URL" }, { name: "repository_owner", label: "Owner" }, { name: "repository_name", label: "Repo name" }, { name: "branch", label: "Branch" }, { name: "target_date", label: "Target", type: "date" }, { name: "progress", label: "Progress", type: "number" }]} />
      <ModuleDashboard title="Milestones" apiPath="/api/v1/projects/milestones" titleField="title" fields={[{ name: "project_id", label: "Project ID" }, { name: "title", label: "Milestone", required: true }, { name: "target_date", label: "Target", type: "date" }]} />
      <ModuleDashboard title="Issues" apiPath="/api/v1/projects/issues" titleField="title" fields={[{ name: "project_id", label: "Project ID" }, { name: "title", label: "Issue", required: true }, { name: "labels", label: "Labels", type: "list" }]} />
      <ModuleDashboard title="Branches" apiPath="/api/v1/projects/branches" titleField="name" fields={[{ name: "project_id", label: "Project ID" }, { name: "name", label: "Branch", required: true }]} />
      <ModuleDashboard title="Releases" apiPath="/api/v1/projects/releases" titleField="tag" fields={[{ name: "project_id", label: "Project ID" }, { name: "tag", label: "Tag", required: true }, { name: "name", label: "Name" }]} />
      <ModuleDashboard title="Documentation" apiPath="/api/v1/projects/documentation" titleField="title" fields={[{ name: "project_id", label: "Project ID" }, { name: "title", label: "Title", required: true }, { name: "content", label: "Content", type: "textarea" }]} />
      <ModuleDashboard title="Assignments" apiPath="/api/v1/projects/assignments" titleField="title" fields={[{ name: "title", label: "Assignment", required: true }, { name: "deadline", label: "Deadline", type: "datetime" }]} />
      <ModuleDashboard title="Deployment info" apiPath="/api/v1/projects/deployments" titleField="environment" fields={[{ name: "project_id", label: "Project ID" }, { name: "environment", label: "Environment" }, { name: "version", label: "Version" }, { name: "url", label: "URL" }]} />
      <ReportView title="Project progress" path="/api/v1/analytics/project-progress" params={{ period_days: "30" }} />
    </SimplePage>
  );
}
