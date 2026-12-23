// Uzun sohbetin eski mesajlarını bölüm bölüm yükler. Üstteki düğme de, aranan mesaja gitmek de
// bunu kullanır. Aynı bölüm iki kez istenmez.
import { useRef, useState } from "react";

import { browserClient } from "@codit/api-client/browser";

import { loadMessages } from "./conversation";
import { rejectedText } from "./problem-text";
import type { SavedMessages } from "./use-chat";

export type OlderMessages = ReturnType<typeof useOlderMessages>;

export function useOlderMessages(
  workspaceId: string | null,
  conversationId: string | null,
  cursor: string | null,
  onLoaded: (older: SavedMessages) => void,
) {
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isBusy = useRef(false);

  async function load() {
    if (!workspaceId || !conversationId || !cursor || isBusy.current) return;
    isBusy.current = true;
    setIsLoading(true);
    setError(null);
    const result = await loadMessages(browserClient(), workspaceId, conversationId, cursor);
    isBusy.current = false;
    setIsLoading(false);
    if (result.status === "ready") onLoaded(result.data);
    else if (result.status === "signed-out") setError(rejectedText("unauthenticated"));
    else setError("Eski mesajlar yüklenemedi. Biraz sonra yeniden dene.");
  }

  return { cursor, hasMore: cursor !== null, isLoading, error, load };
}
