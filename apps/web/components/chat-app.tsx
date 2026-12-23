// Giriş yapan kullanıcının ekranı: kenar çubuğu ve seçili sohbet. Hangi sohbetin açık olduğunu
// adres söyler. Sohbet değişince sayfa baştan açılmaz, bu yüzden liste yerinde kalır.
"use client";
import type { ModelSummary } from "@codit/api-client";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import type { ConversationPage } from "@/lib/conversation";
import type { SavedChat } from "@/lib/use-chat";
import { CreditsProvider } from "@/lib/use-credits";
import { useConversationSearch } from "@/lib/use-conversation-search";
import { useConversations } from "@/lib/use-conversations";
import type { JumpTarget } from "@/lib/use-jump-to-message";
import { ModelsProvider } from "@/lib/use-models";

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
  // Adreste "?mesaj=" ile yazan mesaj. Sohbet orada açılır.
  target: JumpTarget | null;
};

export function ChatApp({ name, workspaceId, conversations, models, saved }: Props) {
  const list = useConversations(workspaceId, conversations);
  const search = useConversationSearch(workspaceId);
  const router = useRouter();
  const id = usePathname().match(/^\/sohbet\/([^/]+)$/)?.[1] ?? null;
  const seq = Number(useSearchParams().get("mesaj")) || null;
  const [view, setView] = useState<View>({
    key: 0,
    id,
    isAsked: false,
    startedId: null,
    target: seq === null ? null : { seq, nonce: 0 },
  });

  if (id !== view.id) {
    const isSameChat = id !== null && id === view.startedId;
    const next = isSameChat ? { ...view, id } : freshView(view, id);
    setView({ ...next, target: targetOf(view, seq) });
  } else if (seq !== (view.target?.seq ?? null)) {
    setView({ ...view, target: targetOf(view, seq) });
  }

  // Sohbet artık kayıtlı. Adresi değişir ki sayfa yenilenince kaybolmasın. Kullanıcı bu arada
  // başka bir sohbete geçtiyse adres artık "/" değildir ve ona dokunulmaz.
  useEffect(() => {
    if (view.startedId && location.pathname === "/") {
      window.history.replaceState(null, "", pathOf(view.startedId));
    }
  }, [view.startedId]);

  function open(next: string | null, nextSeq?: number) {
    // Yeni sohbet arama sonuçlarının arasında görünmezdi.
    if (next === null) search.clear();
    if (next !== id || (nextSeq ?? null) !== seq) {
      window.history.pushState(null, "", pathOf(next, nextSeq));
    }
    // Aynı sonuca yeniden basıldı, o mesaja yeniden gidilir.
    else if (nextSeq) setView({ ...view, target: targetOf(view, nextSeq) });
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
      // Mesajlarda arama uzun sürebildiği için her cevapta yenilenmez.
      search.titles.refresh();
      setView((now) => (now.key === view.key && !now.id ? { ...now, startedId } : now));
    },
    // Sayfa sunucudan yeniden okunur, sohbetin yerine onay ekranı gelir.
    onConsentRequired: () => router.refresh(),
    onNewChat: () => open(null),
    target: view.target,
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
  return { key: view.key + 1, id, isAsked: false, startedId: null, target: null };
}

function targetOf(view: View, seq: number | null): JumpTarget | null {
  return seq === null ? null : { seq, nonce: (view.target?.nonce ?? 0) + 1 };
}
