import { redirect } from "next/navigation";

import { JarvisHud } from "@/components/jarvis/jarvis-hud";
import { getServerSession } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function JarvisPage() {
  const { data: session } = await getServerSession();

  if (!session) {
    redirect("/login");
  }

  return (
    <JarvisHud
      mode={session.mode}
      initialAutonomyPaused={session.autonomy_paused}
    />
  );
}
