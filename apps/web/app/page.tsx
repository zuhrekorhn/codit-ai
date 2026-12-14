import { cookies } from "next/headers";

import { ChatApp } from "@/components/chat-app";
import { gatewayClient, getSession } from "@/lib/bff";
import { loadConversations } from "@/lib/conversation";
import { loadModels } from "@/lib/models";
import { loadVisitor } from "@/lib/profile";

import { Consent } from "./consent";
import { Home } from "./home";

export default async function Page({ searchParams }: PageProps<"/">) {
  const { accessToken } = await getSession(await cookies());
  const { giris, onay, hesap } = await searchParams;

  const visitor = await loadVisitor(accessToken);

  if (visitor.status === "consent") {
    return <Consent asked={visitor.asked} saveFailed={onay === "hata"} />;
  }
  if (visitor.status !== "ready") {
    return (
      <Home visitor={visitor} loginFailed={giris === "hata"} accountDeleted={hesap === "silindi"} />
    );
  }
  const { name, workspaceId } = visitor;
  // Token'ı olmayan ziyaretçi yukarıda "anonymous" olarak ayrıldı.
  const client = gatewayClient(accessToken!);
  const [conversations, models] = await Promise.all([
    loadConversations(client, workspaceId),
    loadModels(client),
  ]);
  return (
    <ChatApp name={name} workspaceId={workspaceId} conversations={conversations} models={models} />
  );
}
