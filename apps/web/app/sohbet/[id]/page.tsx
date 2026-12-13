// Kayıtlı bir sohbet. Sayfa yenilenince ya da adresi açılınca konuşma buradan devam eder.
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";

import { Home } from "@/app/home";
import { Chat } from "@/components/chat";
import { loadConversation } from "@/lib/conversation";
import { loadVisitor } from "@/lib/profile";
import { getSession } from "@/lib/session";
import { toTurns } from "@/lib/turns";

export default async function Page({ params }: PageProps<"/sohbet/[id]">) {
  const { id } = await params;
  const { accessToken } = await getSession(await cookies());
  const visitor = await loadVisitor(accessToken);
  if (visitor.status !== "ready" || !accessToken) redirect("/");

  const { name, workspaceId } = visitor;
  const conversation = await loadConversation(accessToken, workspaceId, id);
  if (conversation.status === "missing") notFound();
  if (conversation.status === "unavailable") {
    return (
      <Home
        visitor={{ status: "unavailable" }}
        loginFailed={false}
        retryHref={`/sohbet/${encodeURIComponent(id)}`}
      />
    );
  }
  const saved = { id, hasOlder: conversation.hasOlder, ...toTurns(conversation.messages) };
  return <Chat name={name} workspaceId={workspaceId} saved={saved} />;
}
