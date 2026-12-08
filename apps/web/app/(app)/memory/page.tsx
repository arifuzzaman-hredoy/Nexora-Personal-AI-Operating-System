import { redirect } from "next/navigation";

import MemoryDashboard from "@/components/memory/memory-dashboard";
import { getServerMemoryStats, getServerSession } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function MemoryPage() {
  const [{ data: session }, statsResult] = await Promise.all([
    getServerSession(),
    getServerMemoryStats(),
  ]);

  if (!session) {
    redirect("/login");
  }

  return (
    <MemoryDashboard
      initialStats={statsResult.data ?? null}
      statsReachable={statsResult.reachable}
    />
  );
}
