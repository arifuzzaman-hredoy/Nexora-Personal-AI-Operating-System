import { redirect } from "next/navigation";

import { DevicesPanel } from "@/components/devices-panel";
import { ApiUnreachable } from "@/components/api-unreachable";
import { getServerSession } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function DevicesPage() {
  const session = await getServerSession();
  if (!session.reachable) return <ApiUnreachable />;
  if (!session.data) redirect("/login");

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Devices</h1>
        <p className="mt-1 text-sm text-muted">
          Web, desktop, mobile and Telegram are surfaces on one system — register, heartbeat and revoke them here.
        </p>
      </div>
      <DevicesPanel />
    </div>
  );
}
