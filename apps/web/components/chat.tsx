// Sohbet ekranı. Parçaları bir araya getirir, durum lib/use-chat.ts'tedir.
"use client";
import { ArrowDown } from "lucide-react";
import { useRef } from "react";

import { Button } from "@codit/ui/components/button";

import { rejectedText } from "@/lib/problem-text";
import type { Turn } from "@/lib/turns";
import { type SavedChat, useChat } from "@/lib/use-chat";
import { useFollowBottom } from "@/lib/use-follow-bottom";

import { Composer } from "./composer";
import { Rail } from "./rail";
import { TurnView } from "./turn";

const STARTERS = [
  "Bir konuyu basitçe anlat: ",
  "Şu metni daha anlaşılır yaz: ",
  "Şu e-postaya kibar bir cevap hazırla: ",
];

type Props = {
  name: string;
  workspaceId: string;
  // Boşsa yeni bir sohbet açılır.
  saved?: SavedChat & { hasOlder: boolean };
};

export function Chat({ name, workspaceId, saved }: Props) {
  const { turns, rejected, draft, setDraft, isBusy, send } = useChat(workspaceId, saved);
  const { boxRef, contentRef, isFollowing, toBottom } = useFollowBottom();
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const isEmpty = turns.length === 0;

  return (
    <div className="flex h-dvh flex-col md:flex-row">
      <Rail name={name} />
      <main className="relative flex min-h-0 flex-1 flex-col">
        {/* Boşken yer kaplamaz, kutu sayfanın ortasında durur. İlk mesajla kutu aşağı iner. */}
        <div
          ref={boxRef}
          className={isEmpty ? "flex-1" : "min-h-0 flex-1 overflow-y-auto overscroll-contain"}
        >
          <div ref={contentRef} className="mx-auto flex max-w-3xl flex-col gap-10 px-4 py-8">
            {saved?.hasOlder && (
              <p className="text-center text-sm text-muted-foreground">
                Bu sohbet çok uzun, burada yalnızca son mesajlar görünüyor.
              </p>
            )}
            {turns.map((turn) => (
              <TurnView key={turn.key} turn={turn} />
            ))}
          </div>
        </div>

        <div className="mx-auto w-full max-w-3xl px-4 pb-3">
          {isEmpty && (
            <h1 className="mb-6 text-center text-2xl font-semibold tracking-tight text-balance md:text-3xl">
              Merhaba {name}, nereden başlayalım?
            </h1>
          )}
          {!isFollowing && (
            <div className="relative">
              <Button
                variant="outline"
                size="icon"
                className="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full shadow-md"
                aria-label="En alta in"
                title="En alta in"
                onClick={toBottom}
              >
                <ArrowDown />
              </Button>
            </div>
          )}
          {rejected && (
            <p role="alert" className="mb-2 px-2 text-sm text-destructive">
              {rejectedText(rejected.code)}{" "}
              {rejected.code === "unauthenticated" && (
                <a href="/auth/login" className="font-medium underline underline-offset-4">
                  Giriş yap
                </a>
              )}
            </p>
          )}
          <Composer
            inputRef={inputRef}
            value={draft}
            onChange={setDraft}
            isBusy={isBusy}
            onSend={() => {
              toBottom();
              void send();
            }}
          />
          {isEmpty && (
            <Starters
              onPick={(text) => {
                setDraft(text);
                inputRef.current?.focus();
              }}
            />
          )}
          <p className="mt-2 text-center text-xs text-muted-foreground">
            Yapay zekâ hata yapabilir. Önemli bilgileri kontrol et.
          </p>
        </div>
        {isEmpty && <div className="flex-[1.4]" />}
        <Announcer turn={turns.at(-1)} />
      </main>
    </div>
  );
}

// Seçilen örnek gönderilmez, kutuya yazılır. Kullanıcı devamını kendisi getirir.
function Starters({ onPick }: { onPick: (text: string) => void }) {
  return (
    <div className="mt-4 flex flex-wrap justify-center gap-2">
      {STARTERS.map((starter) => (
        <Button
          key={starter}
          variant="outline"
          size="sm"
          className="rounded-full font-normal"
          onClick={() => onPick(starter)}
        >
          {starter.replace(/: $/, "")}
        </Button>
      ))}
    </div>
  );
}

// Ekran okuyucu için. Akan her parça okunsaydı anlaşılmazdı, bu yüzden cevap bitince okunur.
function Announcer({ turn }: { turn: Turn | undefined }) {
  const { status, text } = turn?.answer ?? {};
  return (
    <p role="status" className="sr-only">
      {status === "finished" && text}
      {(status === "thinking" || status === "streaming") && "Cevap hazırlanıyor."}
      {status === "waiting" && "Bağlantı koptu, cevap hazırlanmaya devam ediyor."}
    </p>
  );
}
