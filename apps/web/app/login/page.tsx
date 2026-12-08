import { redirect } from "next/navigation";

import { ApiUnreachable } from "@/components/api-unreachable";
import { AuthCard } from "@/components/auth/auth-card";
import { LoginForm } from "@/components/auth/login-form";
import { SetupForm } from "@/components/auth/setup-form";
import { getServerSession, getSetupStatus } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function LoginPage() {
  const { data: session } = await getServerSession();
  if (session) {
    redirect("/dashboard");
  }

  const { data: status, reachable } = await getSetupStatus();
  if (!reachable) {
    return <ApiUnreachable />;
  }

  const setupRequired = !status?.setup_completed;

  return setupRequired ? (
    <AuthCard
      title="Welcome to NEXORA"
      description="Create the single owner account. This is the only account the system will ever have."
    >
      <SetupForm />
    </AuthCard>
  ) : (
    <AuthCard title="Sign in" description="Your session is protected by a secure, HTTP-only cookie.">
      <LoginForm />
    </AuthCard>
  );
}
