// Kenar çubuğundaki aramanın durumu. Başlıklar ve mesajlar ayrı uçlarda aranır, biri yavaşlasa ya
// da hata verse de diğerinin sonucu görünür.
import { useEffect, useRef, useState } from "react";

import { browserClient } from "@codit/api-client/browser";

import {
  type FoundMessages,
  type FoundTitles,
  searchConversations,
  searchMessages,
} from "./conversation";

// Kullanıcı yazarken her harfte istek gitmesin. Mesajlarda arama daha pahalı olduğu için daha
// uzun beklenir.
const TITLE_DELAY_MS = 250;
const MESSAGE_DELAY_MS = 500;
// Sözleşmedeki sınır.
const MIN_MESSAGE_QUERY = 3;

export type SearchState<Data> = {
  status: "idle" | "searching" | "failed";
  // Son gelen sonuç. Yenisi beklenirken ekranda kalır.
  found: (Data & { query: string }) | null;
  // Aynı metni hemen yeniden arar. Arama yoksa bir şey yapmaz.
  refresh: () => void;
};

export type ConversationSearch = ReturnType<typeof useConversationSearch>;

export function useConversationSearch(workspaceId: string) {
  const [text, setText] = useState("");
  const titles = useDelayedSearch<FoundTitles>(TITLE_DELAY_MS, (query, signal) =>
    searchConversations(browserClient(), workspaceId, query, signal),
  );
  const messages = useDelayedSearch<FoundMessages>(MESSAGE_DELAY_MS, (query, signal) =>
    searchMessages(browserClient(), workspaceId, query, signal),
  );
  const isLongEnough = canSearchMessages(text);

  function change(next: string) {
    setText(next);
    titles.search(next.trim());
    messages.search(canSearchMessages(next) ? next.trim() : "");
  }

  return {
    text,
    isActive: text.trim() !== "",
    titles: titles.state,
    // Metin mesajlarda aramak için kısaysa null.
    messages: isLongEnough ? messages.state : null,
    change,
    clear: () => change(""),
    // Sohbet silinince ya da adı değişince iki sonuç da yenilenir.
    refresh: () => {
      titles.state.refresh();
      messages.state.refresh();
    },
  };
}

// Sunucu harfleri sayar, JavaScript'in length'i bir emojiyi iki sayardı.
function canSearchMessages(text: string) {
  return [...text.trim()].length >= MIN_MESSAGE_QUERY;
}

function useDelayedSearch<Data>(
  delay: number,
  load: (query: string, signal: AbortSignal) => Promise<Data | null>,
) {
  const [status, setStatus] = useState<SearchState<Data>["status"]>("idle");
  const [found, setFound] = useState<SearchState<Data>["found"]>(null);
  // Cevap akarken de çağrılabilir, bu yüzden aranan metin burada da durur.
  const query = useRef("");
  // Bekleyen ya da süren aramayı durdurur. Geç gelen eski cevap ekrana yazılmaz.
  const stop = useRef<() => void>(undefined);

  useEffect(() => () => stop.current?.(), []);

  function search(next: string) {
    if (next === query.current) return;
    query.current = next;
    start(delay);
  }

  function start(wait: number) {
    stop.current?.();
    if (!query.current) {
      setStatus("idle");
      setFound(null);
      return;
    }
    const wanted = query.current;
    const aborter = new AbortController();
    const timer = setTimeout(() => void run(wanted, aborter.signal), wait);
    stop.current = () => {
      clearTimeout(timer);
      aborter.abort();
    };
    setStatus("searching");
  }

  async function run(wanted: string, signal: AbortSignal) {
    const result = await load(wanted, signal);
    if (signal.aborted) return;
    setStatus(result ? "idle" : "failed");
    // Okunamayınca eski sonuç da kalkar, yoksa yeni metnin sonucu sanılırdı.
    setFound(result && { ...result, query: wanted });
  }

  const state: SearchState<Data> = { status, found, refresh: () => start(0) };
  return { state, search };
}
