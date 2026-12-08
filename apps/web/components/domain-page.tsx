import { redirect } from "next/navigation";

import { getServerSession } from "@/lib/server";

export async function requireSession() {
  const { data: session } = await getServerSession();
  if (!session) {
    redirect("/login");
  }
  return session;
}
