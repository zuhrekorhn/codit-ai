// Uzun sohbetin en üstünde duran düğme. Ekrandakilerden daha eski mesajları yükler.
import { useState } from "react";

import { Button } from "@codit/ui/components/button";

import { browserClient } from "@codit/api-client/browser";
import { loadConversation } from "@/lib/conversation";
import { rejectedText } from "@/lib/problem-text";
import type { SavedChat } from "@/lib/use-chat";

type Props = {
  workspaceId: string;
  conversationId: string;
  cursor: string;
  onLoaded: (older: SavedChat) => void;
};

export function OlderMessages({ workspaceId, conversationId, cursor, onLoaded }: Props) {
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    // Düğme kapatılmaz, yoksa klavyeyle gezen kullanıcı yerini kaybederdi.
    if (isLoading) return;
    setIsLoading(true);
    setError(null);
    const result = await loadConversation(browserClient(), workspaceId, conversationId, cursor);
    setIsLoading(false);
    if (result.status === "ready") onLoaded(result.saved);
    else if (result.status === "signed-out") setError(rejectedText("unauthenticated"));
    else setError("Eski mesajlar yüklenemedi. Biraz sonra yeniden dene.");
  }

  return (
    <div className="flex flex-col items-center gap-2">
      {error && (
        <p role="alert" className="text-center text-sm text-destructive">
          {error}
        </p>
      )}
      <Button variant="outline" size="sm" onClick={() => void load()}>
        {isLoading ? "Yükleniyor" : "Daha eski mesajları göster"}
      </Button>
    </div>
  );
}
