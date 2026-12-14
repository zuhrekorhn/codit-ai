// Kayıtlı bir sohbet. Sayfa yenilenince ya da adresi açılınca konuşma buradan devam eder.
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";

import { Home } from "@/app/home";
import { ChatApp } from "@/components/chat-app";
import { gatewayClient, getSession } from "@/lib/bff";
import { loadConversation, loadConversations } from "@/lib/conversation";
import { loadModels } from "@/lib/models";
import { loadVisitor } from "@/lib/profile";

export default async function Page({ params }: PageProps<"/sohbet/[id]">) {
  const { id } = await params;
  const { accessToken } = await getSession(await cookies());
  const visitor = await loadVisitor(accessToken);
  if (visitor.status !== "ready" || !accessToken) redirect("/");

  const { name, workspaceId } = visitor;
  const client = gatewayClient(accessToken);
  const [conversation, conversations, models] = await Promise.all([
    loadConversation(client, workspaceId, id),
    loadConversations(client, workspaceId),
    loadModels(client),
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
      models={models}
      saved={conversation.data}
    />
  );
}
