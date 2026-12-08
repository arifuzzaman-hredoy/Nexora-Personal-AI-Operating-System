import { redirect } from "next/navigation";

import { ChatWorkspace } from "@/components/chat/chat-workspace";
import {
  getServerConversations,
  getServerSession,
  getServerUsage,
} from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function ChatPage() {
  const [{ data: session }, conversations, usage] = await Promise.all([
    getServerSession(),
    getServerConversations(),
    getServerUsage(),
  ]);

  if (!session) {
    redirect("/login");
  }

  return (
    <ChatWorkspace
      initialConversations={conversations.data ?? []}
      initialUsage={usage.data ?? null}
      mode={session.mode}
      autonomyPaused={session.autonomy_paused}
    />
  );
}
