// Sınavın soruları ve cevapları. Cevap açılınca görünür, çünkü sette yüzlerce soru var.
import type { EvalAnswer } from "@codit/api-client";
import Link from "next/link";

import { addressOf } from "@/lib/address";
import { resultOf, RESULTS } from "@/lib/eval-text";
import { durationText } from "@/lib/request-text";
import { roundedUsdText } from "@/lib/usage-text";

import { Badge } from "./status-badge";

// chosen: adresteki süzgeç. Boşsa bütün sorular görünür.
type Props = { answers: EvalAnswer[]; href: string; chosen: string | undefined };

export function EvalAnswers({ answers, href, chosen }: Props) {
  const rows = answers.map((answer) => ({ answer, result: resultOf(answer) }));
  const shown = rows.filter(({ result }) => !chosen || result.key === chosen);
  const links = [
    { key: undefined, name: "Hepsi", count: rows.length },
    ...RESULTS.map(({ key, name }) => ({
      key,
      name,
      count: rows.filter(({ result }) => result.key === key).length,
    })).filter(({ key, count }) => count > 0 || key === chosen),
  ];
  return (
    <section aria-labelledby="cevaplar" className="flex flex-col gap-3">
      <h2 id="cevaplar" className="text-base font-semibold">
        Sorular ve cevaplar
      </h2>
      <nav aria-label="Sonuca göre süz" className="flex w-fit flex-wrap rounded-md bg-muted p-1">
        {links.map(({ key, name, count }) => (
          <Link
            key={name}
            href={`${addressOf(href, key ? { sonuc: key } : {})}#cevaplar`}
            aria-current={key === chosen ? "true" : undefined}
            className="rounded-sm px-3 py-1 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current=true]:bg-card aria-[current=true]:font-medium aria-[current=true]:text-foreground aria-[current=true]:shadow-xs"
          >
            {name} {count}
          </Link>
        ))}
      </nav>
      {shown.length === 0 && <p className="text-sm">Bu sonuçta soru yok.</p>}
      <ol className="divide-y rounded-xl border bg-card text-sm text-card-foreground empty:hidden">
        {shown.map(({ answer, result }) => (
          <li key={answer.question_id} className="flex flex-col gap-2 px-5 py-4">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-muted-foreground">
              <Badge tone={result.tone}>{result.name}</Badge>
              <span>{answer.question_id}</span>
              <span>{durationText(answer.total_ms)}</span>
              <span>{roundedUsdText(answer.cost, 4)}</span>
            </div>
            <LongText text={answer.prompt} />
            {answer.expected.length > 0 && (
              <p className="wrap-anywhere text-muted-foreground">
                Beklenen: {answer.expected.join(" ya da ")}
              </p>
            )}
            <AnswerText answer={answer} />
          </li>
        ))}
      </ol>
    </section>
  );
}

const SUMMARY =
  "w-fit cursor-pointer rounded-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50";
const TEXT = "wrap-anywhere whitespace-pre-wrap";
const LONG = 400;

function LongText({ text }: { text: string }) {
  if (text.length <= LONG) return <p className={TEXT}>{text}</p>;
  return (
    <details>
      <summary className="cursor-pointer wrap-anywhere">{text.slice(0, LONG)}…</summary>
      <p className={`mt-2 border-l-2 pl-3 ${TEXT}`}>{text}</p>
    </details>
  );
}

function AnswerText({ answer: { answer, scoring, error_code: code } }: { answer: EvalAnswer }) {
  if (answer === null) {
    return <p className="text-muted-foreground">Cevap alınamadı{code && `: ${code}`}</p>;
  }
  return (
    <details>
      <summary className={SUMMARY}>Cevabı göster</summary>
      {/* Model adını bilerek okunan cevap kör okumanın sonucunu etkiler. */}
      {scoring === "blind" && (
        <p className="mt-2 text-warning">
          Bu cevap model adı gizliyken okunacak. Şimdi okursan kararın etkilenebilir.
        </p>
      )}
      <p className={`mt-2 border-l-2 pl-3 ${TEXT}`}>{answer}</p>
    </details>
  );
}
