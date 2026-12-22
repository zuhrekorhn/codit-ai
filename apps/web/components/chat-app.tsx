// Giriş yapan kullanıcının ekranı: kenar çubuğu ve seçili sohbet. Hangi sohbetin açık olduğunu
// adres söyler. Sohbet değişince sayfa baştan açılmaz, bu yüzden liste yerinde kalır.
"use client";
import type { ModelSummary } from "@codit/api-client";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import type { ConversationPage } from "@/lib/conversation";
import type { SavedChat } from "@/lib/use-chat";
import { CreditsProvider } from "@/lib/use-credits";
import { useConversations } from "@/lib/use-conversations";
import { ModelsProvider } from "@/lib/use-models";
import { useTitleSearch } from "@/lib/use-title-search";

import { Chat } from "./chat";
import { SavedConversation } from "./saved-conversation";
import { pathOf, Sidebar } from "./sidebar";

type Props = {
  name: string;
  workspaceId: string;
  // Listenin ilk bölümü. null ise okunamamıştır.
  conversations: ConversationPage | null;
  // Seçilebilen modeller. null ise okunamamıştır.
  models: ModelSummary[] | null;
  // Sayfa bir sohbetin adresiyle açıldıysa o sohbet. Sonradan açılanları tarayıcı okur.
  saved?: SavedChat;
};

type View = {
  // Değişince sohbet ekranı sıfırdan kurulur.
  key: number;
  // Adresteki sohbet. null: yeni sohbet.
  id: string | null;
  // Yeni sohbette ilk soru gönderildi.
  isAsked: boolean;
  // Yeni sohbetin ilk soruyla aldığı kimlik. Adres buna dönünce ekran yerinde kalır.
  startedId: string | null;
};

export function ChatApp({ name, workspaceId, conversations, models, saved }: Props) {
  const list = useConversations(workspaceId, conversations);
  const search = useTitleSearch(workspaceId);
  const router = useRouter();
  const id = usePathname().match(/^\/sohbet\/([^/]+)$/)?.[1] ?? null;
  const [view, setView] = useState<View>({ key: 0, id, isAsked: false, startedId: null });

  if (id !== view.id) {
    const isSameChat = id !== null && id === view.startedId;
    setView(isSameChat ? { ...view, id } : freshView(view, id));
  }

  // Sohbet artık kayıtlı. Adresi değişir ki sayfa yenilenince kaybolmasın. Kullanıcı bu arada
  // başka bir sohbete geçtiyse adres artık "/" değildir ve ona dokunulmaz.
  useEffect(() => {
    if (view.startedId && location.pathname === "/") {
      window.history.replaceState(null, "", pathOf(view.startedId));
    }
  }, [view.startedId]);

  function open(next: string | null) {
    // Yeni sohbet arama sonuçlarının arasında görünmezdi.
    if (next === null) search.clear();
    if (next !== id) window.history.pushState(null, "", pathOf(next));
    // Adres zaten "/" ama ekranda cevabı beklenen bir soru var.
    else if (next === null && view.isAsked) setView(freshView(view, null));
  }

  async function remove(deleted: string) {
    const code = await list.remove(deleted);
    if (!code) search.refresh();
    // Açık olan sohbet silindiyse adresi geçmişte de kalmaz.
    if (!code && location.pathname === pathOf(deleted)) {
      window.history.replaceState(null, "", pathOf(null));
    }
    return code;
  }

  async function rename(id: string, title: string) {
    const code = await list.rename(id, title);
    if (!code) search.refresh();
    return code;
  }

  const chat = {
    name,
    workspaceId,
    onAsked: () => setView((now) => (now.key === view.key ? { ...now, isAsked: true } : now)),
    onStarted: (startedId: string) => {
      void list.refresh();
      search.refresh();
      setView((now) => (now.key === view.key && !now.id ? { ...now, startedId } : now));
    },
    // Sayfa sunucudan yeniden okunur, sohbetin yerine onay ekranı gelir.
    onConsentRequired: () => router.refresh(),
    onNewChat: () => open(null),
  };
  const isFromServer = view.key === 0 && saved;

  return (
    <CreditsProvider workspaceId={workspaceId}>
      <div className="flex h-dvh flex-col md:flex-row">
        <Sidebar
          name={name}
          list={list}
          search={search}
          activeId={id}
          onOpen={open}
          onRename={rename}
          onDelete={remove}
        />
        <main className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <ModelsProvider first={models}>
            {view.id === null || view.startedId || isFromServer ? (
              <Chat key={view.key} saved={isFromServer || undefined} {...chat} />
            ) : (
              <SavedConversation key={view.key} id={view.id} {...chat} />
            )}
          </ModelsProvider>
        </main>
      </div>
    </CreditsProvider>
  );
}

function freshView(view: View, id: string | null): View {
  return { key: view.key + 1, id, isAsked: false, startedId: null };
}
