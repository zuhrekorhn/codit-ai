import { cookies } from "next/headers";

import { ChatApp } from "@/components/chat-app";
import { GuestChat } from "@/components/guest-chat";
import { TrialHandover } from "@/components/trial-handover";
import { gatewayClient, getSession, getTrial } from "@/lib/bff";
import { loadConversations } from "@/lib/conversation";
import { latestLegalPath } from "@/lib/legal";
import { loadModels } from "@/lib/models";
import { loadVisitor } from "@/lib/profile";
import { loadGuestChat } from "@/lib/signup-options";
import { loadTrialConversation } from "@/lib/trial-conversation";

import { Consent } from "./consent";
import { AnonymousNotice, Home } from "./home";

export default async function Page({ searchParams }: PageProps<"/">) {
  const cookieStore = await cookies();
  const { accessToken } = await getSession(cookieStore);
  const { giris, onay, hesap } = await searchParams;

  const visitor = await loadVisitor(accessToken);

  if (visitor.status === "consent") {
    return <Consent asked={visitor.asked} saveFailed={onay === "hata"} />;
  }
  const guestSettings = visitor.status === "anonymous" ? await loadGuestChat() : null;
  if (guestSettings) {
    const { token } = await getTrial(cookieStore);
    return (
      <GuestChat
        saved={await loadTrialConversation(token)}
        siteKey={guestSettings.siteKey}
        privacyHref={latestLegalPath("privacy_notice")}
      >
        <AnonymousNotice loginFailed={giris === "hata"} accountDeleted={hesap === "silindi"} />
      </GuestChat>
    );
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
  const chatApp = (
    <ChatApp name={name} workspaceId={workspaceId} conversations={conversations} models={models} />
  );
  // Misafirken yazdığı sohbet henüz hesabına bağlanmamışsa.
  const trial = await getTrial(cookieStore);
  const isWaiting = trial.draftId || (await loadTrialConversation(trial.token));
  if (!isWaiting) return chatApp;
  return <TrialHandover draftId={trial.draftId}>{chatApp}</TrialHandover>;
}
