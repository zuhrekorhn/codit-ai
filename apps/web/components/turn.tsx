// Bir soru ve cevabı. Soru kullanıcının yazdığı gibi düz metin, cevap markdown olarak görünür.
import type { ImageOptions, MediaEstimate } from "@codit/api-client";
import { Globe } from "lucide-react";
import { memo, type ReactNode, useState } from "react";

import { isSpendingCode } from "@/lib/credits";
import { optionsText } from "@/lib/image-options";
import {
  failedText,
  imageFailedText,
  ratingFailedText,
  regenerateFailedText,
} from "@/lib/problem-text";
import { type Answer, isSuccessful, type Turn } from "@/lib/turns";
import { useModelName } from "@/lib/use-models";
import { useRating } from "@/lib/use-rating";
import { useVersions } from "@/lib/use-versions";

import { AnswerActions } from "./answer-actions";
import { AttachedImages } from "./attached-images";
import { ImageResult, ImageWaiting } from "./image-answer";
import { Markdown } from "@codit/markdown";
import { ReportAnswer } from "./report-answer";
import { Sources } from "./sources";

type Props = {
  // null: yazan bir misafir. O yalnızca hata veren cevabı yeniden isteyebilir.
  workspaceId: string | null;
  conversationId: string | null;
  turn: Turn;
  // Sohbette elle seçili metin modeli. Otomatik seçimde ve misafirde null.
  pickedModelId: string | null;
  // Aramadan bu mesaja gelindi, kısa süre arka planı renklenir.
  isMarked?: boolean;
  // Bu ayardaki görselin yaklaşık tutarı. Bilinmiyorsa null.
  estimateOf: (options: ImageOptions) => MediaEstimate | null;
  // Yalnızca son soruda ve cevap beklenmezken vardır.
  onRegenerate?: () => void;
};

// Cevabın bitip bitmediği bilinmiyorsa yeniden denemek yerine sayfayı yenilemek gerekir.
const UNKNOWN_END = ["answer_unreachable", "unauthenticated"];

// Aramadan gelince kaydırılacak yer.
export function turnId(key: string) {
  return `turn-${key}`;
}

// memo: cevap akarken yalnızca o cevap yeniden çizilir, önceki mesajlar değil.
export const TurnView = memo(function TurnView(props: Props) {
  const { workspaceId, conversationId, turn, isMarked, estimateOf, onRegenerate } = props;
  const { pickedModelId } = props;
  const { question, regenerateFailed } = turn;
  const { answer, isFailed, show, showCurrent } = useVersions(workspaceId, conversationId, turn);
  const { rating, rate, failedCode } = useRating(workspaceId, answer);
  // Bu ekranda şikâyet edilen sürümler. Kayıtlı olanları sunucu söyler.
  const [reported, setReported] = useState<string[]>([]);
  const modelName = useModelName(workspaceId && answer.modelId);
  const canRate = workspaceId !== null && isSuccessful(answer) && answer.id !== undefined;
  const isDone = answer.status === "finished" || answer.status === "failed";
  const canRegenerate =
    onRegenerate &&
    turn.answer.id &&
    (workspaceId !== null || turn.answer.status === "failed") &&
    !UNKNOWN_END.includes(turn.answer.errorCode ?? "");
  const variants = workspaceId ? turn.variants : 1;
  return (
    <article
      id={turnId(turn.key)}
      tabIndex={-1}
      data-marked={isMarked || undefined}
      className="flex scroll-mt-6 flex-col gap-6 rounded-lg ring-8 ring-transparent transition-[background-color,box-shadow] duration-700 outline-none data-marked:bg-accent/60 data-marked:ring-accent/60 motion-reduce:transition-none"
    >
      {workspaceId && turn.attached && (
        <AttachedImages workspaceId={workspaceId} fileIds={turn.attached} />
      )}
      {question && (
        <div
          data-testid="question"
          className={`max-w-[85%] self-end rounded-2xl bg-secondary px-4 py-2.5 wrap-anywhere whitespace-pre-wrap text-secondary-foreground ${turn.attached ? "-mt-4" : ""}`}
        >
          <span className="sr-only">Sen: </span>
          {question}
        </div>
      )}
      {turn.image && (
        <p className="-mt-4 self-end text-xs text-muted-foreground">
          Görsel · {optionsText(turn.image)}
        </p>
      )}
      <div className="flex flex-col gap-3 leading-7">
        {answer.text && (
          <div>
            <span className="sr-only">Codit AI: </span>
            <Markdown text={answer.text} isStreaming={!isDone} />
          </div>
        )}
        {answer.image && answer.status === "generating" && <ImageWaiting image={answer.image} />}
        {answer.image && workspaceId && isSuccessful(answer) && (
          <ImageResult
            workspaceId={workspaceId}
            image={answer.image}
            prompt={question}
            estimate={estimateOf(answer.image.options)}
          />
        )}
        {answer.isSearching && !isDone && answer.status !== "waiting" ? (
          <Searching />
        ) : (
          <AnswerState answer={answer} pickedModelId={pickedModelId} />
        )}
        {isDone && answer.isSearchUnpaid && (
          <Note>Kalan kredin web aramasına yetmedi, cevap internette aranmadan yazıldı.</Note>
        )}
        {answer.status === "finished" && answer.sources && <Sources sources={answer.sources} />}
        {answer !== turn.answer && (
          <Note>{`Sohbet bu cevapla değil, ${turn.answer.variant}. cevapla devam ediyor.`}</Note>
        )}
        {/* Kredi uyarısı burada değil, yazı kutusunun üstünde çıkar. */}
        {(isFailed || (regenerateFailed && !isSpendingCode(regenerateFailed.code))) && (
          <p role="alert" className="text-sm text-destructive">
            {isFailed
              ? "Bu cevap yüklenemedi. Biraz sonra yeniden dene."
              : regenerateFailedText(
                  regenerateFailed?.code ?? "unknown",
                  pickedModelId !== null && !answer.image,
                )}
          </p>
        )}
        {isDone && (variants > 1 || canRate || canRegenerate || modelName) && (
          <AnswerActions
            variant={answer.variant}
            variants={variants}
            onShow={(variant) => void show(variant)}
            isFailed={answer.status === "failed"}
            isImage={answer.image !== undefined}
            rating={rating}
            modelName={modelName}
            onRate={canRate ? (next) => void rate(next) : undefined}
            onRegenerate={
              canRegenerate
                ? () => {
                    showCurrent();
                    onRegenerate();
                  }
                : undefined
            }
          >
            {canRate && answer.id && (
              <ReportAnswer
                workspaceId={workspaceId}
                messageId={answer.id}
                isReported={answer.isReported || reported.includes(answer.id)}
                onReported={() => setReported((ids) => [...ids, answer.id!])}
              />
            )}
          </AnswerActions>
        )}
        {failedCode && (
          <p role="alert" className="text-sm text-destructive">
            {ratingFailedText(failedCode)}
          </p>
        )}
      </div>
    </article>
  );
});

function AnswerState({ answer, pickedModelId }: { answer: Answer; pickedModelId: string | null }) {
  switch (answer.status) {
    case "thinking":
      return <Dots />;
    case "generating":
      // Bekleme kartı süreyi kendisi gösterir.
      return null;
    case "waiting":
      return (
        <Note>
          <Dots />
          Bağlantın koptu ama cevabın hazırlanıyor. Bitince burada görünecek.
        </Note>
      );
    case "failed": {
      const code = answer.errorCode ?? "unknown";
      // Metin başladıysa model cevap vermiş, cevap yarıda kalmıştır.
      const isPicked = pickedModelId !== null && answer.modelId === pickedModelId && !answer.text;
      return (
        <p role="alert" className="text-sm text-destructive">
          {answer.image ? imageFailedText(code) : failedText(code, isPicked)}
        </p>
      );
    }
    case "finished":
      if (answer.image) {
        return isSuccessful(answer) ? null : <Note>Görsel gelmedi. Yeniden oluşturabilirsin.</Note>;
      }
      if (answer.finishReason === "length") {
        return (
          <Note>
            {answer.isShortened
              ? "Kalan kredin bu kadarına yetti, cevap burada bitti."
              : "Cevap uzunluk sınırına ulaştığı için burada bitti."}
          </Note>
        );
      }
      if (answer.finishReason === "cancelled") return <Note>Cevabı durdurdun.</Note>;
      if (answer.finishReason === "content_filter") {
        return <Note>Cevap, modelin içerik kuralları nedeniyle tamamlanmadı.</Note>;
      }
      return answer.text ? null : <Note>Model boş bir cevap verdi.</Note>;
    case "streaming":
      return null;
  }
}

function Searching() {
  return (
    <Note>
      <Globe aria-hidden className="size-4 animate-pulse motion-reduce:animate-none" />
      İnternette aranıyor
    </Note>
  );
}

function Note({ children }: { children: ReactNode }) {
  return <p className="flex items-center gap-3 text-sm text-muted-foreground">{children}</p>;
}

function Dots() {
  return (
    <span aria-hidden className="inline-flex h-7 items-center gap-1">
      {["", "[animation-delay:200ms]", "[animation-delay:400ms]"].map((delay) => (
        <span
          key={delay}
          className={`size-1.5 animate-pulse rounded-full bg-muted-foreground motion-reduce:animate-none ${delay}`}
        />
      ))}
    </span>
  );
}
