import { SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ApprovalCenter } from "@/components/approval-center";

export const dynamic = "force-dynamic";

export default async function ApprovalsPage() {
  await requireSession();
  return (
    <SimplePage title="Approvals" description="Single-use, hash-bound approvals. Expiration. Replay protection. Re-authentication. User retains final control.">
      <ApprovalCenter />
    </SimplePage>
  );
}
