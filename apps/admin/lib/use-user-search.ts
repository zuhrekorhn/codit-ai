// Üye listesinin durumu: aranan metin, gelen üyeler ve sıradaki sayfa. Tarayıcıda çalışır.
import { useRef, useState } from "react";

import { browserClient } from "@codit/api-client/browser";

import { type Failure, failureOf, TIMEOUT_MS } from "./failure";
import { readUsers, type UserPage } from "./users";

// Servis daha kısa aramayı reddeder.
export const MIN_QUERY = 2;
// Her harfte istek gitmesin diye yazma durunca beklenir.
const TYPING_PAUSE_MS = 300;

const UNREACHABLE = "Üyeler şu an okunamadı. Biraz sonra tekrar dener misin?";
const FAILED = {
  401: "Oturumun bitmiş.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: UNREACHABLE,
};
const STATUS_CODE = { "signed-out": 401, forbidden: 403, unavailable: 0 };

// shownQuery: görünen listeyi getiren arama. Arama başarısız olursa kutudaki metinden farklı kalır.
type State = {
  text: string;
  page: UserPage;
  shownQuery?: string;
  isLoading: boolean;
  failure: Failure | null;
};

export function useUserSearch(first: UserPage) {
  const [state, setState] = useState<State>({
    text: "",
    page: first,
    isLoading: false,
    failure: null,
  });
  const timer = useRef<number>(undefined);
  const running = useRef<AbortController>(undefined);

  // Yeni istek eskisini iptal eder. Yoksa geç gelen eski cevap yenisinin üstüne yazılabilirdi.
  function cancel() {
    window.clearTimeout(timer.current);
    running.current?.abort();
  }

  async function load(query?: string, shown?: UserPage) {
    cancel();
    const controller = new AbortController();
    running.current = controller;
    setState((old) => ({ ...old, isLoading: true, failure: null }));
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(TIMEOUT_MS)]);
    const cursor = shown?.nextCursor ?? undefined;
    const loaded = await readUsers(browserClient(), { query, cursor, signal }).catch(() => ({
      status: "unavailable" as const,
    }));
    if (controller.signal.aborted) return;
    if (loaded.status !== "ready") {
      const failure = failureOf(STATUS_CODE[loaded.status], FAILED);
      return setState((old) => ({ ...old, isLoading: false, failure }));
    }
    const page = { ...loaded, users: [...(shown?.users ?? []), ...loaded.users] };
    setState((old) => ({ ...old, page, shownQuery: query, isLoading: false }));
  }

  function search(text: string) {
    cancel();
    const length = text.trim().length;
    if (length === 0) return setState({ text, page: first, isLoading: false, failure: null });
    const isLongEnough = length >= MIN_QUERY;
    setState((old) => ({ ...old, text, isLoading: isLongEnough, failure: null }));
    if (isLongEnough)
      timer.current = window.setTimeout(() => void load(text.trim()), TYPING_PAUSE_MS);
  }

  return { ...state, search, showMore: () => load(state.shownQuery, state.page) };
}
