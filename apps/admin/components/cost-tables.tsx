// Maliyet sayfasının tabloları: firmaya ve modele göre harcama.
import Link from "next/link";
import type { ReactNode } from "react";

import type { AdminModel, ModelUsage } from "@codit/api-client";

import type { ProviderCost } from "@/lib/cost-breakdown";
import { PROVIDER_TEXT } from "@/lib/model-text";
import type { Provider } from "@/lib/providers";
import { requestsHref } from "@/lib/request-filters";
import { tokenCountText } from "@/lib/token-count";
import { shareText, spentText } from "@/lib/usage-text";

import { Card } from "./card";

const LINK =
  "rounded-sm font-medium wrap-anywhere underline-offset-2 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50";
const WIDE = "hidden sm:table-cell";

type ProvidersProps = {
  costs: ProviderCost[];
  total: number;
  hrefOf: (provider: Provider) => string;
};

export function ProviderCosts({ costs, total, hrefOf }: ProvidersProps) {
  return (
    <Card
      title="Firmaya göre harcama"
      note="Yedeğe geçilen istekte her firmanın tutarı kendi satırındadır. 26 Aralık 2026'dan önceki isteklerde ikisi de cevabı veren firmadadır."
    >
      <Table
        heads={
          <>
            <th scope="col">Firma</th>
            <th scope="col">Harcama</th>
            <th scope="col">Pay</th>
          </>
        }
      >
        {costs.map(({ provider, cost }) => (
          <tr key={provider} className="[&>td]:py-3 [&>td]:pl-4">
            <th scope="row" className="py-3 text-left font-normal">
              {provider === null ? (
                "Firması belli değil"
              ) : (
                <Link href={hrefOf(provider)} className={LINK}>
                  {PROVIDER_TEXT[provider]}
                </Link>
              )}
            </th>
            <td className="whitespace-nowrap">{spentText(cost)}</td>
            <td>{shareText(cost.total_cost, total)}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

// catalog null ise modeller okunamadı, adların yerinde kimlik yazar.
type ModelsProps = {
  models: ModelUsage[];
  catalog: AdminModel[] | null;
  total: number;
  rangeParams: Record<string, string>;
};

export function ModelCosts({ models, catalog, total, rangeParams }: ModelsProps) {
  const known = new Map(catalog?.map((model) => [model.id, model]));
  return (
    <Card
      title="Modele göre harcama"
      note="Token sayıları yalnızca cevabı veren çağrınındır. Tutarda aramalar ve başarısız denemeler de var, bu yüzden tutar token'dan hesaplanamaz."
    >
      <Table
        heads={
          <>
            <th scope="col">Model</th>
            <th scope="col" className={WIDE}>
              Okunan token
            </th>
            <th scope="col" className={WIDE}>
              Yazılan token
            </th>
            <th scope="col">Harcama</th>
            <th scope="col">Pay</th>
          </>
        }
      >
        {models.map((row) => {
          const { model_id: id } = row;
          const model = id === null ? undefined : known.get(id);
          return (
            <tr key={id} className="align-top [&>td]:py-3 [&>td]:pl-4">
              <th scope="row" className="py-3 text-left font-normal">
                {id === null ? (
                  "Model seçilmeden hata verenler"
                ) : (
                  <Link href={requestsHref(rangeParams, { model: id })} className={LINK}>
                    {model?.display_name ?? id}
                  </Link>
                )}
                {model && <p className="text-muted-foreground">{PROVIDER_TEXT[model.provider]}</p>}
              </th>
              <td className={WIDE}>{tokenCountText(row.input_tokens)}</td>
              <td className={WIDE}>{tokenCountText(row.output_tokens)}</td>
              <td className="whitespace-nowrap">{spentText(row)}</td>
              <td>{shareText(row.total_cost, total)}</td>
            </tr>
          );
        })}
      </Table>
    </Card>
  );
}

function Table({ heads, children }: { heads: ReactNode; children: ReactNode }) {
  return (
    <table className="w-full text-right tabular-nums">
      <thead className="text-muted-foreground">
        <tr className="[&>th]:pb-2 [&>th]:pl-4 [&>th]:font-medium [&>th:first-child]:pl-0 [&>th:first-child]:text-left">
          {heads}
        </tr>
      </thead>
      <tbody className="divide-y border-t">{children}</tbody>
    </table>
  );
}
