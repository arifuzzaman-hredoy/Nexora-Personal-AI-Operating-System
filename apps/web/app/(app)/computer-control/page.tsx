import { SimplePage } from "@/components/module-dashboard";
import { requireSession } from "@/components/domain-page";
import { ComputerControlConsole } from "@/components/computer-control";

export const dynamic = "force-dynamic";

export default async function ComputerControlPage() {
  await requireSession();
  return (
    <SimplePage title="Computer Control" description="Permission-controlled computer + workflow automation. Explicit allowlists. Approvals. Emergency stop. No unrestricted remote control.">
      <ComputerControlConsole />
    </SimplePage>
  );
}
