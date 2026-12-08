import { redirect } from "next/navigation";

import { getServerSession } from "@/lib/server";

export default async function HomePage() {
  const { data: session } = await getServerSession();
  redirect(session ? "/dashboard" : "/login");
}
