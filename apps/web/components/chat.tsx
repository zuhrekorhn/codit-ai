// Sohbet ekranı. Parçaları bir araya getirir, durum lib/use-chat.ts'tedir.
"use client";
import { ArrowDown } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { withoutCitations } from "@codit/markdown/citations";
import { isSpendingCode } from "@/lib/credits";
import { keepDraft } from "@/lib/draft";
import { DEFAULT_IMAGE, useImageEstimates } from "@/lib/image-options";
import { modelFailedText, rejectedText, searchFailedText } from "@/lib/problem-text";
import { isSuccessful, type Turn } from "@/lib/turns";
import { type ChatEvents, type SavedChat, useChat } from "@/lib/use-chat";
import { useCredits } from "@/lib/use-credits";
import { useFollowBottom } from "@/lib/use-follow-bottom";
import { type JumpTarget, useJumpToMessage } from "@/lib/use-jump-to-message";
import { useOlderMessages } from "@/lib/use-older-messages";
import { useSearchSupport } from "@/lib/use-search-choice";

import { Composer, isTouchScreen } from "./composer";
import { ImageChips, ImageEstimate, SearchOffChip, ToolsMenu } from "./image-mode";
import { ClosedModelNote, ModelPicker } from "./model-picker";
import { OlderMessages } from "./older-messages";
import { SignupDialog } from "./signup-dialog";
import { SpendingNotice } from "./spending-notice";
import { turnId, TurnView } from "./turn";

const STARTERS = [
  "Bir konuyu basitçe anlat: ",
  "Şu metni daha anlaşılır yaz: ",
  "Şu e-postaya kibar bir cevap hazırla: ",
];

type Props = {
  // Misafirin adı da çalışma alanı da yoktur.
  name?: string;
  workspaceId: string | null;
  // Boşsa yeni bir sohbet açılır.
  saved?: SavedChat;
  // Kutunun altında, yapay zekâ uyarısından sonra yazılan not.
  notice?: ReactNode;
  // Misafirde yoktur.
  onNewChat?: () => void;
  // Sohbet bu mesajda açılır. null ise en altta açılır.
  target?: JumpTarget | null;
} & ChatEvents;

export function Chat(props: Props) {
  const { name, workspaceId, saved, notice, onNewChat, target = null, ...events } = props;
  const isGuest = workspaceId === null;
  const chat = useChat(workspaceId, saved, events);
  const { turns, conversationId, olderCursor, rejected, draft, setDraft, isBusy, send } = chat;
  const { boxRef, contentRef, isFollowing, toBottom, holdPlace, showAt } = useFollowBottom(
    turns[0]?.key,
  );
  const older = useOlderMessages(workspaceId, conversationId, olderCursor, (loaded) => {
    holdPlace();
    chat.addOlder(loaded);
  });
  const jump = useJumpToMessage(target, turns, older, (key) => {
    const element = document.getElementById(turnId(key));
    if (!element) return;
    showAt(element);
    // Klavye ve ekran okuyucu da oradan devam etsin.
    element.focus({ preventScroll: true });
  });
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const isEmpty = turns.length === 0;
  // Misafirin mesajı üye olmadan cevaplanamaz: hakkı bitti ya da yazıyla görsel istedi.
  const needsSignup =
    isGuest && ["trial_exhausted", "membership_required"].includes(rejected?.code ?? "");
  const [isSignupClosed, setIsSignupClosed] = useState(false);
  // Görsel modunu açmak isteyen misafire kayıt penceresi açılır.
  const [isImageSignupOpen, setIsImageSignupOpen] = useState(false);
  const { image, setImage, search } = chat;
  const searchSupport = useSearchSupport(chat.model.modelId);
  const hasSearch = !isGuest && searchSupport !== "hidden";
  // Yeni sohbetin kimliği gelene kadar seçimleri kaydedecek yer yok.
  const isUnsaved = isBusy && !conversationId;
  const hasImage = turns.some(({ answer }) => answer.image && isSuccessful(answer));
  const estimateOf = useImageEstimates(workspaceId, image !== null || hasImage);
  const refusedCode = rejected ? rejected.code : turns.at(-1)?.regenerateFailed?.code;
  const spendingCode = isSpendingCode(refusedCode) ? refusedCode : undefined;

  // Cevap bitti, harcanan kredi birazdan düşer.
  const { refreshSoon } = useCredits();
  const wasBusy = useRef(isBusy);
  useEffect(() => {
    if (wasBusy.current && !isBusy) refreshSoon();
    wasBusy.current = isBusy;
  }, [isBusy, refreshSoon]);

  // Yazılan metin de yeni sohbete taşınır.
  function moveToNewChat(key: string) {
    keepDraft(key, draft, null);
    onNewChat?.();
  }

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
          {workspaceId && conversationId && older.hasMore && <OlderMessages older={older} />}
          {turns.map((turn) => (
            <TurnView
              key={turn.key}
              turn={turn}
              isMarked={turn.key === jump.markedKey}
              workspaceId={workspaceId}
              conversationId={conversationId}
              estimateOf={estimateOf}
              onRegenerate={
                turn === turns.at(-1) && !isBusy
                  ? () => {
                      jump.cancel();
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
            {isGuest ? "Nereden başlayalım?" : `Merhaba ${name}, nereden başlayalım?`}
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
        {jump.isLoading && (
          <p role="status" className="mb-2 px-2 text-sm text-muted-foreground">
            Mesaja gidiliyor
          </p>
        )}
        {jump.hasFailed && (
          <p role="alert" className="mb-2 px-2 text-sm text-destructive">
            Mesaja gidilemedi.{" "}
            <button
              type="button"
              className="font-medium underline underline-offset-4"
              onClick={() => void older.load()}
            >
              Tekrar dene
            </button>
          </p>
        )}
        {spendingCode && (
          <SpendingNotice
            code={spendingCode}
            isGuest={isGuest}
            question={rejected ? { key: rejected.key, text: draft } : undefined}
            // Görselde model seçimi yok, otomatik seçime geçmek bir şey değiştirmez.
            onAuto={chat.model.modelId && !image ? () => void chat.model.choose(null) : undefined}
            onNewChat={
              onNewChat && rejected && !isEmpty ? () => moveToNewChat(rejected.key) : undefined
            }
          />
        )}
        {rejected && !needsSignup && !spendingCode && (
          <Rejected code={rejected.code} isGuest={isGuest} isImage={rejected.image !== undefined} />
        )}
        {rejected && needsSignup && (
          <p role="status" className="mb-2 px-2 text-sm">
            {rejectedText(rejected.code, isGuest)}{" "}
            <button
              type="button"
              className="font-medium underline underline-offset-4"
              onClick={() => setIsSignupClosed(false)}
            >
              Üye ol ya da giriş yap
            </button>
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
        {search.failedCode && (
          <p role="alert" className="mb-2 px-2 text-sm text-destructive">
            {searchFailedText(search.failedCode)}
          </p>
        )}
        {!rejected && <ClosedModelNote modelId={chat.model.modelId} />}
        <Composer
          inputRef={inputRef}
          value={draft}
          onChange={setDraft}
          isBusy={isBusy}
          canStop={chat.canStop}
          isStopping={chat.stop === "asked"}
          placeholder={image ? "Görseli anlat" : "Bir şey sor"}
          tools={
            image ? (
              <ImageChips options={image} onChange={setImage} onClose={() => setImage(null)} />
            ) : (
              <>
                <ToolsMenu
                  onImage={() => (isGuest ? setIsImageSignupOpen(true) : setImage(DEFAULT_IMAGE))}
                  search={
                    hasSearch
                      ? {
                          isOn: search.isOn,
                          isBlocked: searchSupport === "blocked",
                          isDisabled: isUnsaved,
                          onChange: (isOn) => void search.choose(isOn),
                        }
                      : undefined
                  }
                />
                {hasSearch && !search.isOn && searchSupport === "ready" && (
                  <SearchOffChip isDisabled={isUnsaved} onOpen={() => void search.choose(true)} />
                )}
              </>
            )
          }
          beside={
            image ? (
              <ImageEstimate estimate={estimateOf(image)} />
            ) : isGuest ? null : (
              <ModelPicker
                modelId={chat.model.modelId}
                onChoose={(modelId) => void chat.model.choose(modelId)}
                isDisabled={isUnsaved}
              />
            )
          }
          onStop={chat.requestStop}
          onSend={() => {
            jump.cancel();
            toBottom();
            setIsSignupClosed(false);
            void send();
          }}
        />
        {image && (
          <p className="mt-1 px-2 text-xs text-muted-foreground">
            Her görsel yalnızca kendi isteğinden oluşur.
          </p>
        )}
        {isEmpty && !image && (
          <Starters
            onPick={(text) => {
              setDraft(text);
              inputRef.current?.focus();
            }}
          />
        )}
        <p className="mt-2 text-center text-xs text-muted-foreground">
          Yapay zekâ hata yapabilir. Önemli bilgileri kontrol et. {notice}
        </p>
      </div>
      {isEmpty && <div className="flex-[1.4]" />}
      <Announcer turn={turns.at(-1)} />
      {rejected && needsSignup && (
        <SignupDialog
          reason={rejected.code === "membership_required" ? "image" : "trial"}
          isOpen={!isSignupClosed}
          onClose={() => setIsSignupClosed(true)}
          draft={{ id: rejected.key, text: draft }}
        />
      )}
      {isGuest && (
        <SignupDialog
          reason="image"
          isOpen={isImageSignupOpen}
          onClose={() => setIsImageSignupOpen(false)}
        />
      )}
    </>
  );
}

type RejectedProps = { code: string; isGuest: boolean; isImage: boolean };

function Rejected({ code, isGuest, isImage }: RejectedProps) {
  return (
    <p role="alert" className="mb-2 px-2 text-sm text-destructive">
      {rejectedText(code, isGuest, isImage)}{" "}
      {["unauthenticated", "trial_session_claimed"].includes(code) && (
        <a href="/auth/login" className="font-medium underline underline-offset-4">
          Giriş yap
        </a>
      )}
    </p>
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
  const { status, text, finishReason, isSearching } = turn?.answer ?? {};
  return (
    <p role="status" className="sr-only">
      {status === "finished" && withoutCitations(text ?? "")}
      {finishReason === "cancelled" && " Cevap durduruldu."}
      {(status === "thinking" || status === "streaming") &&
        (isSearching ? "İnternette aranıyor." : "Cevap hazırlanıyor.")}
      {status === "waiting" && "Bağlantı koptu, cevap hazırlanmaya devam ediyor."}
      {status === "generating" && "Görsel oluşturuluyor."}
    </p>
  );
}
