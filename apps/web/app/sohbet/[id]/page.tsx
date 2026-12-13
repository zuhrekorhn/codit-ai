// Kayıtlı bir sohbet. Sayfa yenilenince ya da adresi açılınca konuşma buradan devam eder.
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";

import { Home } from "@/app/home";
import { ChatApp } from "@/components/chat-app";
import { loadConversation, loadConversations } from "@/lib/conversation";
import { gatewayClient } from "@/lib/gateway";
import { loadVisitor } from "@/lib/profile";
import { getSession } from "@/lib/session";

export default async function Page({ params }: PageProps<"/sohbet/[id]">) {
  const { id } = await params;
  const { accessToken } = await getSession(await cookies());
  const visitor = await loadVisitor(accessToken);
  if (visitor.status !== "ready" || !accessToken) redirect("/");

  const { name, workspaceId } = visitor;
  const client = gatewayClient(accessToken);
  const [conversation, conversations] = await Promise.all([
    loadConversation(client, workspaceId, id),
    loadConversations(client, workspaceId),
  ]);
  if (conversation.status === "missing") notFound();
  if (conversation.status !== "ready") {
    return (
      <Home
        visitor={{ status: "unavailable" }}
        loginFailed={false}
        retryHref={`/sohbet/${encodeURIComponent(id)}`}
      />
    );
  }
  return (
    <ChatApp
      name={name}
      workspaceId={workspaceId}
      conversations={conversations}
      saved={conversation.saved}
    />
  );
}
