import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function AcademicsPage() {
  await requireSession();
  return (
    <SimplePage title="Academics" description="Institutions, courses, syllabus, schedules, exams, assignments, results, study, notes, progress, goals.">
      <ModuleDashboard title="Institutions" apiPath="/api/v1/academics/institutions" titleField="name" fields={[{ name: "name", label: "Institution", required: true }, { name: "type", label: "Type" }, { name: "location", label: "Location" }]} />
      <ModuleDashboard title="Departments" apiPath="/api/v1/academics/departments" titleField="name" fields={[{ name: "name", label: "Department", required: true }, { name: "code", label: "Code" }]} />
      <ModuleDashboard title="Courses" apiPath="/api/v1/academics/courses" titleField="name" fields={[{ name: "name", label: "Course", required: true }, { name: "code", label: "Code" }, { name: "instructor", label: "Instructor" }, { name: "term", label: "Term" }]} />
      <ModuleDashboard title="Subjects" apiPath="/api/v1/academics/subjects" titleField="name" fields={[{ name: "name", label: "Subject", required: true }]} />
      <ModuleDashboard title="Chapters" apiPath="/api/v1/academics/chapters" titleField="title" fields={[{ name: "title", label: "Chapter", required: true }, { name: "position", label: "Position", type: "number" }, { name: "progress", label: "Progress", type: "number" }]} />
      <ModuleDashboard title="Topics" apiPath="/api/v1/academics/topics" titleField="title" fields={[{ name: "title", label: "Topic", required: true }, { name: "confidence", label: "Confidence (0-5)", type: "number" }, { name: "difficulty", label: "Difficulty", type: "select", options: ["easy", "medium", "hard"] }]} />
      <ModuleDashboard title="Syllabus" apiPath="/api/v1/academics/syllabus" titleField="title" fields={[{ name: "title", label: "Syllabus", required: true }, { name: "content", label: "Content", type: "textarea" }]} />
      <ModuleDashboard title="Class schedule" apiPath="/api/v1/academics/schedules" titleField="title" fields={[{ name: "title", label: "Class", required: true }, { name: "day_of_week", label: "Day (0=Mon)", type: "number" }, { name: "start_time", label: "Start", type: "text", placeholder: "09:00:00" }, { name: "end_time", label: "End", type: "text", placeholder: "10:00:00" }]} />
      <ModuleDashboard title="Exams" apiPath="/api/v1/academics/exams" titleField="title" fields={[{ name: "title", label: "Exam", required: true }, { name: "exam_date", label: "Date & time", type: "datetime", required: true }, { name: "location", label: "Location" }]} />
      <ModuleDashboard title="Assignments" apiPath="/api/v1/academics/assignments" titleField="title" fields={[{ name: "title", label: "Assignment", required: true }, { name: "deadline", label: "Deadline", type: "datetime" }, { name: "priority", label: "Priority", type: "select", options: ["low", "medium", "high", "urgent"] }]} />
      <ModuleDashboard title="Results" apiPath="/api/v1/academics/results" titleField="title" fields={[{ name: "title", label: "Result", required: true }, { name: "score", label: "Score", type: "number" }, { name: "max_score", label: "Max score", type: "number" }, { name: "grade", label: "Grade" }]} />
      <ModuleDashboard title="Study plans" apiPath="/api/v1/academics/study-plans" titleField="title" fields={[{ name: "title", label: "Plan", required: true }, { name: "start_date", label: "Start", type: "date" }, { name: "end_date", label: "End", type: "date" }]} />
      <ModuleDashboard title="Revision schedules" apiPath="/api/v1/academics/revision-schedules" titleField="title" fields={[{ name: "title", label: "Revision", required: true }, { name: "scheduled_at", label: "When", type: "datetime", required: true }, { name: "duration_minutes", label: "Minutes", type: "number" }]} />
      <ModuleDashboard title="Study sessions" apiPath="/api/v1/academics/study-sessions" titleField="started_at" fields={[{ name: "duration_minutes", label: "Minutes", type: "number" }, { name: "notes", label: "Notes", type: "textarea" }, { name: "effectiveness", label: "Effectiveness (0-5)", type: "number" }]} />
      <ModuleDashboard title="Academic notes" apiPath="/api/v1/academics/notes" titleField="title" fields={[{ name: "title", label: "Title", required: true }, { name: "content", label: "Content", type: "textarea" }, { name: "tags", label: "Tags", type: "list" }]} />
      <ModuleDashboard title="Academic goals" apiPath="/api/v1/academics/goals" titleField="title" fields={[{ name: "title", label: "Goal", required: true }, { name: "target_value", label: "Target", type: "number" }, { name: "current_value", label: "Current", type: "number" }, { name: "target_date", label: "Target date", type: "date" }]} />
      <div className="grid gap-4 lg:grid-cols-2">
        <ReportView title="Syllabus completion" path="/api/v1/academics/syllabus-completion" />
        <ReportView title="Weak topics" path="/api/v1/academics/weak-topics" />
        <ReportView title="Recommend revision" path="/api/v1/academics/recommend-revision" />
        <ReportView title="Schedule conflicts" path="/api/v1/academics/schedule-conflicts" />
        <ReportView title="Academic progress" path="/api/v1/analytics/academic-progress" params={{ period_days: "30" }} />
      </div>
    </SimplePage>
  );
}
