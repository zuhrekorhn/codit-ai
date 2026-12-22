// İki sınavın sayıları yan yana. Ölçümler satırda, sınavlar sütunda durur.
import type { EvalComparison } from "@codit/api-client";
import Link from "next/link";

import { EVALS_HREF } from "@/lib/eval-text";
import { durationText } from "@/lib/request-text";
import { roundedUsdText } from "@/lib/usage-text";

type Props = { comparison: EvalComparison; baselineName: string; challengerName: string };

export function EvalStandings({ comparison, baselineName, challengerName }: Props) {
  const { baseline, challenger, reading } = comparison;
  const sides = [
    { side: baseline, votes: reading?.votes?.baseline },
    { side: challenger, votes: reading?.votes?.challenger },
  ];
  const total = baseline.run.scored?.question_count ?? 0;
  const equal = reading?.votes?.equal ?? 0;
  const rows = [
    // Yalnızca okunarak puanlanan sette bu satırlar hep sıfır olurdu.
    ...(total > 0
      ? [
          { name: "Doğru", values: sides.map(({ side }) => `${side.correct}/${total}`) },
          { name: "Uydurma", values: sides.map(({ side }) => String(side.invented)) },
          { name: "Bilmiyorum dedi", values: sides.map(({ side }) => String(side.unknown)) },
          { name: "Elle bakılacak", values: sides.map(({ side }) => String(side.review)) },
        ]
      : []),
    {
      name: equal > 0 ? `Okumada seçilen (${equal} soru eşit)` : "Okumada seçilen",
      values: sides.map(({ votes }) => (votes === undefined ? "Okuma bitmedi" : String(votes))),
    },
    {
      name: "İlk metnin gelme süresi",
      values: sides.map(({ side }) => durationText(side.run.median_first_text_ms)),
    },
    { name: "Sınavın tutarı", values: sides.map(({ side }) => roundedUsdText(side.run.cost, 4)) },
  ];
  return (
    <div className="overflow-x-auto rounded-xl border bg-card text-card-foreground">
      <table className="w-full text-left text-sm [&_td]:px-4 [&_td]:py-2.5 [&_th]:px-4 [&_th]:py-2.5">
        <thead className="border-b align-top">
          <tr>
            <td />
            {[
              { title: "Bugünkü seçenek", name: baselineName, id: baseline.run.id },
              { title: "Aday", name: challengerName, id: challenger.run.id },
            ].map(({ title, name, id }) => (
              <th key={id} scope="col" className="font-medium">
                <span className="block text-muted-foreground">{title}</span>
                <Link href={`${EVALS_HREF}/${id}`} className="underline underline-offset-2">
                  {name}
                </Link>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map(({ name, values }) => (
            <tr key={name}>
              <th scope="row" className="font-normal text-muted-foreground">
                {name}
              </th>
              {values.map((value, index) => (
                <td key={index} className="tabular-nums">
                  {value}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
