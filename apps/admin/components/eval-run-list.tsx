// Soru seti sınavlarının tablosu, en yenisi üstte. Dar ekranda yalnızca sınav ve durum kalır,
// sonuç ve tutar sınavın altına iner.
import type { EvalRun } from "@codit/api-client";
import Link from "next/link";

import { EVALS_HREF, runStatus, scoreOf } from "@/lib/eval-text";
import { effortText } from "@/lib/model-text";
import { durationText } from "@/lib/request-text";
import { timeText } from "@/lib/time-text";
import { roundedUsdText } from "@/lib/usage-text";

import { Badge } from "./status-badge";

// fakes: sahte modellerin kimlikleri.
type Props = { runs: EvalRun[]; names: Map<string, string>; fakes: Set<string> };

export function EvalRunList({ runs, names, fakes }: Props) {
  return (
    <div className="overflow-hidden rounded-xl border bg-card text-card-foreground">
      <table className="w-full text-left text-sm">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium">
            <th scope="col">Sınav</th>
            <th scope="col" className="hidden md:table-cell">
              Sonuç
            </th>
            <th scope="col" className="hidden text-right lg:table-cell">
              İlk metin
            </th>
            <th scope="col" className="hidden text-right md:table-cell">
              Tutar
            </th>
            <th scope="col">Durum</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {runs.map((run) => (
            <RunRow key={run.id} run={run} names={names} isFake={fakes.has(run.model_id)} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

type RowProps = { run: EvalRun; names: Map<string, string>; isFake: boolean };

function RunRow({ run, names, isFake }: RowProps) {
  const { score, details } = scoreOf(run);
  const { tone, name, detail } = runStatus(run);
  const cost = roundedUsdText(run.cost, 4);
  return (
    <tr className="relative align-top hover:bg-muted/60 [&>td]:px-4 [&>td]:py-3">
      <td>
        {/* Bağlantının alanı bütün satırı kaplar, satırın her yerine tıklanabilir. */}
        <Link
          href={`${EVALS_HREF}/${run.id}`}
          className="font-medium wrap-anywhere outline-none after:absolute after:inset-0 focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50 focus-visible:after:ring-inset"
        >
          {names.get(run.model_id) ?? run.model_id}
        </Link>
        <p className="text-muted-foreground">
          {run.eval_set}, prompt {run.system_prompt_version}, düşünme:{" "}
          {effortText(run.reasoning_effort as Parameters<typeof effortText>[0])}
        </p>
        <time dateTime={run.created_at} className="text-muted-foreground">
          {timeText(run.created_at)}
        </time>
        <p className="md:hidden">
          {score}, {cost}
          {isFake && " (sahte model, gerçek para değil)"}
        </p>
      </td>
      <td className="hidden md:table-cell">
        <p>{score}</p>
        {details.map((text) => (
          <p key={text} className="text-muted-foreground">
            {text}
          </p>
        ))}
      </td>
      <td className="hidden text-right tabular-nums lg:table-cell">
        {durationText(run.median_first_text_ms)}
      </td>
      <td className="hidden text-right tabular-nums md:table-cell">
        {cost}
        {isFake && <p className="text-muted-foreground">sahte model, gerçek para değil</p>}
      </td>
      <td>
        <Badge tone={tone}>{name}</Badge>
        {detail && <p className="mt-1 text-muted-foreground">{detail}</p>}
      </td>
    </tr>
  );
}
