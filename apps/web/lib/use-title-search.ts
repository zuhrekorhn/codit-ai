// Kenar çubuğundaki başlık aramasının durumu.
import { useEffect, useRef, useState } from "react";

import type { Conversation } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import { searchConversations } from "./conversation";

// Kullanıcı yazarken her harfte istek gitmesin.
const DELAY_MS = 250;

export type TitleSearch = ReturnType<typeof useTitleSearch>;

type Found = { query: string; items: Conversation[]; hasMore: boolean };

export function useTitleSearch(workspaceId: string) {
  const [text, setText] = useState("");
  const [status, setStatus] = useState<"idle" | "searching" | "failed">("idle");
  // Son gelen sonuç. Yenisi beklenirken ekranda kalır.
  const [found, setFound] = useState<Found | null>(null);
  // Cevap akarken de çağrılabilir, bu yüzden aranan metin burada da durur.
  const query = useRef("");
  // Bekleyen ya da süren aramayı durdurur. Geç gelen eski cevap ekrana yazılmaz.
  const stop = useRef<() => void>(undefined);

  useEffect(() => () => stop.current?.(), []);

  function change(next: string) {
    setText(next);
    const isSame = next.trim() === query.current;
    query.current = next.trim();
    if (isSame) return;
    start(DELAY_MS);
  }

  function start(delay: number) {
    stop.current?.();
    if (!query.current) {
      setStatus("idle");
      setFound(null);
      return;
    }
    const wanted = query.current;
    const aborter = new AbortController();
    const timer = setTimeout(() => void run(wanted, aborter.signal), delay);
    stop.current = () => {
      clearTimeout(timer);
      aborter.abort();
    };
    setStatus("searching");
  }

  async function run(wanted: string, signal: AbortSignal) {
    const result = await searchConversations(browserClient(), workspaceId, wanted, signal);
    if (signal.aborted) return;
    setStatus(result ? "idle" : "failed");
    // Okunamayınca eski sonuç da kalkar, yoksa yeni metnin sonucu sanılırdı.
    setFound(result && { query: wanted, ...result });
  }

  return {
    text,
    isActive: text.trim() !== "",
    status,
    found,
    change,
    clear: () => change(""),
    // Sohbet açılınca, silinince ya da adı değişince sonuç yenilenir. Arama yoksa bir şey yapmaz.
    refresh: () => start(0),
  };
}
