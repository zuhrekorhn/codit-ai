import { cookies } from "next/headers";

import { ChatApp } from "@/components/chat-app";
import { GuestChat } from "@/components/guest-chat";
import { SignupDomains } from "@/components/signup-rule";
import { TrialHandover } from "@/components/trial-handover";
import { gatewayClient, getSession, getTrial } from "@/lib/bff";
import { loadConversations } from "@/lib/conversation";
import { latestLegalPath } from "@/lib/legal";
import { loadModels } from "@/lib/models";
import { loadVisitor } from "@/lib/profile";
import { loadSignupOptions } from "@/lib/signup-options";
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
  if (visitor.status === "anonymous") {
    const { guestChat, domains } = await loadSignupOptions();
    const notices = {
      loginFailed: giris === "hata",
      accountDeleted: hesap === "silindi",
      isRejected: giris === "izin-yok",
    };
    if (!guestChat) {
      return (
        <SignupDomains value={domains}>
          <Home visitor={visitor} {...notices} />
        </SignupDomains>
      );
    }
    const { token } = await getTrial(cookieStore);
    return (
      <SignupDomains value={domains}>
        <GuestChat
          saved={await loadTrialConversation(token)}
          siteKey={guestChat.siteKey}
          privacyHref={latestLegalPath("privacy_notice")}
        >
          <AnonymousNotice {...notices} />
        </GuestChat>
      </SignupDomains>
    );
  }
  if (visitor.status !== "ready") return <Home visitor={visitor} loginFailed={false} />;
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
