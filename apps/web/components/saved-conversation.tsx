// Listeden seçilen sohbet. Mesajlarını okur, gelince sohbet ekranını açar.
import { type ComponentProps, type ReactNode, useEffect, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { browserClient } from "@codit/api-client/browser";
import { type Loaded, loadConversation } from "@/lib/conversation";
import { rejectedText } from "@/lib/problem-text";
import type { SavedChat } from "@/lib/use-chat";

import { Chat } from "./chat";

type Props = { id: string; workspaceId: string } & Omit<
  ComponentProps<typeof Chat>,
  "saved" | "workspaceId"
>;

export function SavedConversation({ id, ...chat }: Props) {
  const { workspaceId } = chat;
  const [loaded, setLoaded] = useState<Loaded<SavedChat> | null>(null);
  const [attempt, setAttempt] = useState(1);

  useEffect(() => {
    void loadConversation(browserClient(), workspaceId, id).then(setLoaded);
  }, [workspaceId, id, attempt]);

  switch (loaded?.status) {
    case "ready":
      return <Chat saved={loaded.data} {...chat} />;
    case "missing":
      return <Problem text={rejectedText("not_found")} />;
    case "signed-out":
      return (
        <Problem text={rejectedText("unauthenticated")}>
          <Button asChild variant="outline">
            <a href="/auth/login">Giriş yap</a>
          </Button>
        </Problem>
      );
    case "unavailable":
      return (
        <Problem text="Bu sohbet şu an açılamadı.">
          <Button
            variant="outline"
            onClick={() => {
              setLoaded(null);
              setAttempt(attempt + 1);
            }}
          >
            Tekrar dene
          </Button>
        </Problem>
      );
    default:
      return (
        <p role="status" className="m-auto animate-pulse text-sm text-muted-foreground">
          Sohbet açılıyor
        </p>
      );
  }
}

function Problem({ text, children }: { text: string; children?: ReactNode }) {
  return (
    <div className="m-auto flex flex-col items-center gap-4 p-6 text-center">
      <p role="alert">{text}</p>
      {children}
    </div>
  );
}
