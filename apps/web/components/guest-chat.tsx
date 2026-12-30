// Giriş yapmamış ziyaretçinin ekranı: üstte giriş ve üyelik düğmeleri, altında sohbet (ADR 0014).
"use client";
import { Trash2 } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent, DialogTrigger } from "@codit/ui/components/dialog";

import { forgetDrafts } from "@/lib/draft";
import { proveHuman } from "@/lib/human-check";
import { forgetTrial, startTrial } from "@/lib/start-trial";
import type { SavedChat } from "@/lib/use-chat";
import { ModelsProvider } from "@/lib/use-models";

import { Chat } from "./chat";
import { SignupRule } from "./signup-rule";

type Props = {
  saved: SavedChat | undefined;
  siteKey: string;
  // Aydınlatma metninin güncel sürümü.
  privacyHref: string;
  // Girişin tamamlanamadığı gibi, sayfa açılınca söylenecek şey.
  children?: ReactNode;
};

export function GuestChat({ saved, siteKey, privacyHref, children }: Props) {
  const humanCheck = useRef<HTMLDivElement>(null);
  const [hasChat, setHasChat] = useState(saved !== undefined);
  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center gap-2 p-3">
        <span className="mr-auto px-1 font-semibold tracking-tight">Codit AI</span>
        {hasChat && <ClearChat />}
        <Button asChild variant="outline">
          <a href="/auth/login">Giriş yap</a>
        </Button>
        <Button asChild>
          <a href="/auth/login?yeni=1">Üye ol</a>
        </Button>
      </header>
      <div className="px-4 text-right">
        <SignupRule />
      </div>
      <main className="relative flex min-h-0 min-w-0 flex-1 flex-col">
        {children && <div className="px-4 text-center">{children}</div>}
        {/* Misafir model seçmez, listeyi de okuyamaz. */}
        <ModelsProvider first={null}>
          <Chat
            workspaceId={null}
            saved={saved}
            startTrial={() => startTrial(() => proveHuman(humanCheck.current!, siteKey))}
            onAsked={() => {}}
            onStarted={() => setHasChat(true)}
            onConsentRequired={() => {}}
            notice={
              <>
                Mesajların yurt dışındaki yapay zekâ modellerine gönderilir. Yazmadan önce{" "}
                <a href={privacyHref} target="_blank" className="underline underline-offset-4">
                  aydınlatma metnini
                </a>{" "}
                oku.
              </>
            }
          />
        </ModelsProvider>
        {/* Bot denetimi ancak şüphelenirse burada bir kutu gösterir. */}
        <div ref={humanCheck} className="absolute inset-x-0 bottom-32 z-10 flex justify-center" />
      </main>
    </div>
  );
}

function ClearChat() {
  const [state, setState] = useState<"idle" | "clearing" | "failed">("idle");

  async function clear() {
    setState("clearing");
    if (await forgetTrial()) {
      forgetDrafts();
      location.reload();
    } else setState("failed");
  }

  return (
    <Dialog onOpenChange={() => setState("idle")}>
      <DialogTrigger asChild>
        <Button variant="ghost" title="Sohbeti temizle" aria-label="Sohbeti temizle">
          <Trash2 />
          <span className="hidden sm:inline">Sohbeti temizle</span>
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Sohbet temizlensin mi?"
        description="Bu sohbeti bir daha açamazsın. Bugünkü ücretsiz mesaj hakkın yenilenmez."
      >
        {state === "failed" && (
          <p role="alert" className="text-sm text-destructive">
            Sohbet temizlenemedi. Yeniden dener misin?
          </p>
        )}
        <div className="flex justify-end gap-2">
          <DialogClose asChild>
            <Button variant="outline">Vazgeç</Button>
          </DialogClose>
          <Button
            variant="destructive"
            disabled={state === "clearing"}
            onClick={() => void clear()}
          >
            Temizle
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
