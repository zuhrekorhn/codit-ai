// Sohbet ekranı. Parçaları bir araya getirir, durum lib/use-chat.ts'tedir.
"use client";
import { ArrowDown } from "lucide-react";
import { Fragment, type ReactNode, useEffect, useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { withoutCitations } from "@codit/markdown/citations";
import { isSpendingCode } from "@/lib/credits";
import { keepDraft } from "@/lib/draft";
import { DEFAULT_IMAGE, useImageEstimates } from "@/lib/image-options";
import {
  HELP_LINE,
  HELP_LINE_NUMBER,
  HELP_TEXT,
  modelFailedText,
  rejectedText,
  searchFailedText,
} from "@/lib/problem-text";
import { isSuccessful, type Turn } from "@/lib/turns";
import { IMAGE_TYPES } from "@/lib/shrink-image";
import { type ChatEvents, type SavedChat, useChat } from "@/lib/use-chat";
import { useConversationContext } from "@/lib/use-conversation-context";
import { useCredits } from "@/lib/use-credits";
import { useFollowBottom } from "@/lib/use-follow-bottom";
import { type JumpTarget, useJumpToMessage } from "@/lib/use-jump-to-message";
import { useOlderMessages } from "@/lib/use-older-messages";
import { useImageSupport } from "@/lib/use-models";
import { useSearchSupport } from "@/lib/use-search-choice";

import { AttachmentTray } from "./attachment-tray";
import { Composer, isTouchScreen } from "./composer";
import { ContextRing } from "./context-ring";
import { DropZone } from "./drop-zone";
import { ImageChips, ImageEstimate, SearchOffChip, ToolsMenu } from "./image-mode";
import { ClosedModelNote, ModelPicker, UnseenImagesNote } from "./model-picker";
import { OlderMessages } from "./older-messages";
import { SignupDialog } from "./signup-dialog";
import { SpendingNotice } from "./spending-notice";
import { Gathered, Gathering, SummaryDialog } from "./summary-note";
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
  // Görsel modunu açmak ya da görsel eklemek isteyen misafire kayıt penceresi açılır.
  const [signupReason, setSignupReason] = useState<"image" | "attach" | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const { image, setImage, search, attachments } = chat;
  const hasImages = attachments.items.length > 0;
  const searchSupport = useSearchSupport(chat.model.modelId);
  const imageSupport = useImageSupport(chat.model.modelId);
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

  const lastKey = turns.at(-1)?.key;
  const memory = useConversationContext({ workspaceId, conversationId, isBusy, lastKey });
  const [isSummaryOpen, setIsSummaryOpen] = useState(false);
  // Sohbet sonradan açıldıysa yazı, özetin bittiği yerde durur.
  const summarizedTo = memory.context?.summarized_until_seq ?? null;
  const gatheredKey =
    summarizedTo === null
      ? undefined
      : (memory.gatheredAfter ?? turns.find((turn) => turn.seq === summarizedTo)?.key);

  function attach(files: File[]) {
    if (isGuest) return setSignupReason("attach");
    // Eklenen görselle yeni görsel çizilmez, iki mod birlikte açık kalmaz.
    setImage(null);
    attachments.add(files);
    inputRef.current?.focus();
  }

  // Yazılan metin de yeni sohbete taşınır.
  function moveToNewChat(key: string) {
    keepDraft(key, draft, null, { fileIds: attachments.fileIds });
    onNewChat?.();
  }

  return (
    <>
      <DropZone onDrop={attach} />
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
            <Fragment key={turn.key}>
              <TurnView
                turn={turn}
                pickedModelId={isGuest ? null : chat.model.modelId}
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
              {turn.key === gatheredKey && !(memory.isGathering && turn.key === lastKey) && (
                <Gathered onOpen={() => setIsSummaryOpen(true)} />
              )}
            </Fragment>
          ))}
          {memory.isGathering && <Gathering />}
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
        {memory.error && (
          <p role="alert" className="mb-2 px-2 text-sm text-destructive">
            {memory.error}
          </p>
        )}
        {!rejected && <ClosedModelNote modelId={chat.model.modelId} />}
        {hasImages && (
          <UnseenImagesNote
            modelId={chat.model.modelId}
            onAuto={() => void chat.model.choose(null)}
          />
        )}
        <input
          ref={fileInputRef}
          type="file"
          accept={IMAGE_TYPES.join()}
          multiple
          hidden
          aria-label="Fotoğraf seç"
          onChange={(event) => {
            attach([...(event.target.files ?? [])]);
            // Aynı dosya kaldırılıp yeniden seçilebilsin.
            event.target.value = "";
          }}
        />
        <Composer
          inputRef={inputRef}
          attachments={<AttachmentTray {...attachments} onRemove={attachments.remove} />}
          hasImages={hasImages}
          isBlocked={
            attachments.isUploading ||
            attachments.hasFailed ||
            (hasImages && imageSupport !== "ready")
          }
          onPasteFiles={attach}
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
                  onAttach={() =>
                    isGuest ? setSignupReason("attach") : fileInputRef.current?.click()
                  }
                  onImage={() => (isGuest ? setSignupReason("image") : setImage(DEFAULT_IMAGE))}
                  hasImages={hasImages}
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
              <>
                {memory.context && (
                  <ContextRing
                    context={memory.context}
                    canGather={memory.canGather}
                    onGather={() => {
                      toBottom();
                      void memory.gather();
                    }}
                    onShowSummary={() => setIsSummaryOpen(true)}
                  />
                )}
                <ModelPicker
                  modelId={chat.model.modelId}
                  onChoose={(modelId) => void chat.model.choose(modelId)}
                  isDisabled={isUnsaved}
                />
              </>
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
      {workspaceId && conversationId && (
        <SummaryDialog
          workspaceId={workspaceId}
          conversationId={conversationId}
          isOpen={isSummaryOpen}
          onClose={() => setIsSummaryOpen(false)}
        />
      )}
      {isGuest && (
        <SignupDialog
          reason={signupReason ?? "attach"}
          isOpen={signupReason !== null}
          onClose={() => setSignupReason(null)}
          unsent={draft}
        />
      )}
    </>
  );
}

type RejectedProps = { code: string; isGuest: boolean; isImage: boolean };

function Rejected({ code, isGuest, isImage }: RejectedProps) {
  return (
    <>
      <p role="alert" className="mb-2 px-2 text-sm text-destructive">
        {rejectedText(code, isGuest, isImage)}{" "}
        {["unauthenticated", "trial_session_claimed"].includes(code) && (
          <a href="/auth/login" className="font-medium underline underline-offset-4">
            Giriş yap
          </a>
        )}
      </p>
      {code === "content_blocked_self_harm" && <HelpLine />}
    </>
  );
}

// Kendine zarar verme konusunda engellenen isteğin ardından gösterilir (#368). Hata metninin kırmızı
// alarm paragrafından ayrı duruyor: aynı paragrafa konsa ton sertleşir ve ekran okuyucu üst üste iki
// kez kesinti yapardı. Numara hem okunur metin hem bağlantı, çünkü masaüstünde tel: bağlantısı çoğu
// kullanıcıda bir şey açmaz.
function HelpLine() {
  return (
    <p role="status" className="mb-2 px-2 text-sm text-muted-foreground">
      {HELP_LINE}:{" "}
      <a
        href={`tel:${HELP_LINE_NUMBER}`}
        aria-label={`${HELP_LINE}, ${HELP_LINE_NUMBER}`}
        className="font-medium underline underline-offset-4"
      >
        {HELP_LINE_NUMBER}
      </a>
      . {HELP_TEXT}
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
