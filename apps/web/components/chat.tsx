// Sohbet ekranı. Parçaları bir araya getirir, durum lib/use-chat.ts'tedir.
"use client";
import { ArrowDown } from "lucide-react";
import { useRef } from "react";

import { Button } from "@codit/ui/components/button";

import { modelFailedText, rejectedText } from "@/lib/problem-text";
import type { Turn } from "@/lib/turns";
import { type ChatEvents, type SavedChat, useChat } from "@/lib/use-chat";
import { useFollowBottom } from "@/lib/use-follow-bottom";

import { Composer, isTouchScreen } from "./composer";
import { ClosedModelNote, ModelPicker } from "./model-picker";
import { OlderMessages } from "./older-messages";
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
  saved?: SavedChat;
} & ChatEvents;

export function Chat({ name, workspaceId, saved, ...events }: Props) {
  const chat = useChat(workspaceId, saved, events);
  const { turns, conversationId, olderCursor, rejected, draft, setDraft, isBusy, send } = chat;
  const { boxRef, contentRef, isFollowing, toBottom, holdPlace } = useFollowBottom(turns[0]?.key);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const isEmpty = turns.length === 0;

  return (
    <>
      {/* Boşken yer kaplamaz, kutu sayfanın ortasında durur. İlk mesajla kutu aşağı iner.
          relative: ekran okuyucu için gizlenen yazılar kutudan taşıp sayfayı uzatmasın. */}
      <div
        ref={boxRef}
        className={
          isEmpty
            ? "flex-1"
            : "relative min-h-0 flex-1 overflow-y-auto overscroll-contain [overflow-anchor:none]"
        }
      >
        <div ref={contentRef} className="mx-auto flex max-w-3xl flex-col gap-10 px-4 py-8">
          {conversationId && olderCursor && (
            <OlderMessages
              workspaceId={workspaceId}
              conversationId={conversationId}
              cursor={olderCursor}
              onLoaded={(older) => {
                holdPlace();
                chat.addOlder(older);
              }}
            />
          )}
          {turns.map((turn) => (
            <TurnView
              key={turn.key}
              turn={turn}
              workspaceId={workspaceId}
              conversationId={conversationId}
              onRegenerate={
                turn === turns.at(-1) && !isBusy
                  ? () => {
                      toBottom();
                      void chat.regenerateLast();
                      // Basılan düğme kalkıyor, klavyeyle gezen kullanıcı yerini kaybetmesin.
                      if (!isTouchScreen()) inputRef.current?.focus();
                    }
                  : undefined
              }
            />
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
        {chat.stop === "failed" && (
          <p role="alert" className="mb-2 px-2 text-sm text-destructive">
            Cevap durdurulamadı. Yeniden deneyebilirsin.
          </p>
        )}
        {chat.model.failedCode && (
          <p role="alert" className="mb-2 px-2 text-sm text-destructive">
            {modelFailedText(chat.model.failedCode)}
          </p>
        )}
        {!rejected && <ClosedModelNote modelId={chat.model.modelId} />}
        <Composer
          inputRef={inputRef}
          value={draft}
          onChange={setDraft}
          isBusy={isBusy}
          isStopping={chat.stop === "asked"}
          modelPicker={
            <ModelPicker
              modelId={chat.model.modelId}
              onChoose={(modelId) => void chat.model.choose(modelId)}
              // Yeni sohbetin kimliği gelene kadar seçimi kaydedecek yer yok.
              isDisabled={isBusy && !conversationId}
            />
          }
          onStop={chat.requestStop}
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
    </>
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
  const { status, text, finishReason } = turn?.answer ?? {};
  return (
    <p role="status" className="sr-only">
      {status === "finished" && text}
      {finishReason === "cancelled" && " Cevap durduruldu."}
      {(status === "thinking" || status === "streaming") && "Cevap hazırlanıyor."}
      {status === "waiting" && "Bağlantı koptu, cevap hazırlanmaya devam ediyor."}
    </p>
  );
}
