import { ModuleDashboard, SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { KnowledgeUpload } from "@/components/knowledge-upload";
import { KnowledgeSearch } from "@/components/knowledge-search";
import { ReportView } from "@/components/report-view";

export const dynamic = "force-dynamic";

export default async function KnowledgePage() {
  await requireSession();
  return (
    <SimplePage title="Knowledge" description="Document registry, categories, tags, search, metadata, versioning, links, sources, expiration + retention. Documents are never executed.">
      <KnowledgeSearch />
      <KnowledgeUpload />
      <ModuleDashboard title="Categories" apiPath="/api/v1/knowledge/categories" titleField="name" fields={[{ name: "name", label: "Category", required: true }]} />
      <ModuleDashboard
        title="Documents"
        apiPath="/api/v1/knowledge/documents"
        titleField="title"
        subtitleFields={["kind", "source", "current_version"]}
        fields={[{ name: "title", label: "Title", required: true }, { name: "content", label: "Content", type: "textarea" }, { name: "tags", label: "Tags", type: "list" }, { name: "source", label: "Source" }, { name: "kind", label: "Kind", type: "select", options: ["note", "document", "reference", "article"] }, { name: "expires_at", label: "Expires", type: "datetime" }, { name: "retention", label: "Retention" }]}
      />
      <ModuleDashboard title="Versions" apiPath="/api/v1/knowledge/versions" titleField="title" fields={[{ name: "document_id", label: "Document ID", required: true }, { name: "version", label: "Version", type: "number" }, { name: "content", label: "Content", type: "textarea" }, { name: "change_note", label: "Change note" }]} />
      <ModuleDashboard title="Links" apiPath="/api/v1/knowledge/links" titleField="title" fields={[{ name: "document_id", label: "Document ID", required: true }, { name: "target_document_id", label: "Target document ID" }, { name: "memory_id", label: "Memory ID" }, { name: "url", label: "URL" }, { name: "relation", label: "Relation" }]} />
      <ReportView title="Expiring" path="/api/v1/knowledge/expiring" params={{ days: "30" }} />
    </SimplePage>
  );
}
