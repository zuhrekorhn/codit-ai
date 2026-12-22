// İki sınavın sonucu farklı olan soruları, cevapları yan yana.
import type { EvalAnswer } from "@codit/api-client";

import { Markdown } from "@codit/markdown";

import { resultOf } from "@/lib/eval-text";

import { Badge } from "./status-badge";

type Props = { baseline: EvalAnswer[]; challenger: EvalAnswer[] };

export function EvalDifferences({ baseline, challenger }: Props) {
  const others = new Map(challenger.map((answer) => [answer.question_id, answer]));
  const pairs = baseline.flatMap((first) => {
    const second = others.get(first.question_id);
    // Okunarak puanlanan cevaplar burada görünmez, adı bilinen cevap kör okunamazdı.
    if (!second || first.scoring === "blind") return [];
    return resultOf(first).key === resultOf(second).key ? [] : [{ first, second }];
  });
  return (
    <section aria-labelledby="farklar" className="flex flex-col gap-3">
      <div>
        <h2 id="farklar" className="text-base font-semibold">
          Sonucu farklı olan sorular ({pairs.length})
        </h2>
        <p className="text-sm text-muted-foreground">Okunarak puanlanan sorular burada yoktur.</p>
      </div>
      <ol className="divide-y rounded-xl border bg-card text-sm text-card-foreground empty:hidden">
        {pairs.map(({ first, second }) => (
          <li key={first.question_id} className="flex flex-col gap-2 px-5 py-4">
            <p className="wrap-anywhere whitespace-pre-wrap">{first.prompt}</p>
            {first.expected.length > 0 && (
              <p className="text-muted-foreground">Beklenen: {first.expected.join(" ya da ")}</p>
            )}
            <div className="flex flex-wrap gap-2">
              {[first, second].map((answer, index) => {
                const { tone, name } = resultOf(answer);
                return (
                  <Badge key={index} tone={tone}>
                    {index === 0 ? "Bugünkü" : "Aday"}: {name}
                  </Badge>
                );
              })}
            </div>
            <details>
              <summary className="w-fit cursor-pointer rounded-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50">
                Cevapları göster
              </summary>
              <div className="mt-2 grid gap-4 lg:grid-cols-2">
                {[first, second].map((answer, index) => (
                  <div key={index} className="min-w-0 border-l-2 pl-3">
                    <p className="mb-1 font-medium">{index === 0 ? "Bugünkü seçenek" : "Aday"}</p>
                    <Markdown text={answer.answer ?? "Cevap alınamadı."} isStreaming={false} />
                  </div>
                ))}
              </div>
            </details>
          </li>
        ))}
      </ol>
    </section>
  );
}
