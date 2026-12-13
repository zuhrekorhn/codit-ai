// Bir soru ve cevabı. Cevap şimdilik düz metin, markdown dilim B'de gelecek.
import { memo, type ReactNode } from "react";

import { failedText } from "@/lib/problem-text";
import type { Answer, Turn } from "@/lib/turns";

// memo: cevap akarken yalnızca o cevap yeniden çizilir, önceki mesajlar değil.
export const TurnView = memo(function TurnView({ turn }: { turn: Turn }) {
  const { question, answer } = turn;
  return (
    <article className="flex flex-col gap-6">
      <div className="max-w-[85%] self-end rounded-2xl bg-secondary px-4 py-2.5 wrap-anywhere whitespace-pre-wrap text-secondary-foreground">
        <span className="sr-only">Sen: </span>
        {question}
      </div>
      <div className="flex flex-col gap-3 leading-7">
        {answer.text && (
          <div className="wrap-anywhere whitespace-pre-wrap">
            <span className="sr-only">Codit AI: </span>
            {answer.text}
          </div>
        )}
        <AnswerState answer={answer} />
      </div>
    </article>
  );
});

function AnswerState({ answer }: { answer: Answer }) {
  switch (answer.status) {
    case "thinking":
      return <Dots />;
    case "waiting":
      return (
        <Note>
          <Dots />
          Bağlantın koptu ama cevabın hazırlanıyor. Bitince burada görünecek.
        </Note>
      );
    case "failed":
      return (
        <p role="alert" className="text-sm text-destructive">
          {failedText(answer.errorCode ?? "unknown")}
        </p>
      );
    case "finished":
      if (answer.finishReason === "length") {
        return <Note>Cevap uzunluk sınırına ulaştığı için burada bitti.</Note>;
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
