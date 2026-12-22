// Harcamanın modellere göre dökümü, en pahalısı üstte. Sırayı servis belirler.
import Link from "next/link";

import type { ModelUsage } from "@codit/api-client";

import { tokenCountText } from "@/lib/token-count";
import { shareText, spentText } from "@/lib/usage-text";

import { Card } from "./card";

// names: modelin kimliğinden ekrandaki adı. Adlar okunamadıysa yerinde kimlik yazar.
// fakes: sahte modellerin kimlikleri.
type Props = {
  models: ModelUsage[];
  total: number;
  names: Map<string, string>;
  fakes: Set<string>;
};

export function ModelSpending({ models, total, names, fakes }: Props) {
  return (
    <Card
      title="Modele göre harcama"
      note="Yedeğe geçilen istekte iki modelin harcaması da cevabı veren modelin satırındadır."
    >
      <table className="w-full text-right tabular-nums">
        <thead className="text-muted-foreground">
          <tr className="[&>th]:pb-2 [&>th]:pl-4 [&>th]:font-medium [&>th:first-child]:pl-0 [&>th:first-child]:text-left">
            <th scope="col">Model</th>
            <th scope="col">Harcama</th>
            <th scope="col">Pay</th>
            <th scope="col" className="hidden sm:table-cell">
              İstek
            </th>
            <th scope="col" className="hidden sm:table-cell">
              Hata oranı
            </th>
          </tr>
        </thead>
        <tbody className="divide-y border-t">
          {models.map((model) => (
            <ModelRow
              key={model.model_id}
              model={model}
              total={total}
              names={names}
              fakes={fakes}
            />
          ))}
        </tbody>
      </table>
    </Card>
  );
}

type RowProps = Omit<Props, "models"> & { model: ModelUsage };

function ModelRow({ model, total, names, fakes }: RowProps) {
  const { model_id: id, request_count: requests, failed_count: failed, admin_count: tries } = model;
  return (
    <tr className="align-top [&>td]:py-3 [&>td]:pl-4">
      <th scope="row" className="py-3 text-left font-normal">
        {id === null ? (
          "Model seçilmeden hata verenler"
        ) : (
          <Link
            href={`/modeller/${id}`}
            className="rounded-sm font-medium wrap-anywhere underline-offset-2 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >
            {names.get(id) ?? id}
          </Link>
        )}
        {id !== null && fakes.has(id) && (
          <p className="text-muted-foreground">Sahte model, tutarı gerçek para değil</p>
        )}
        <p className="text-muted-foreground sm:hidden">
          {tokenCountText(requests)} istek, {tokenCountText(failed)} hata
        </p>
        {tries > 0 && (
          <p className="text-muted-foreground">{tokenCountText(tries)} yönetici denemesi</p>
        )}
      </th>
      <td className="whitespace-nowrap">{spentText(model)}</td>
      <td>{shareText(model.total_cost, total)}</td>
      <td className="hidden sm:table-cell">{tokenCountText(requests)}</td>
      <td className="hidden sm:table-cell">{shareText(failed, requests)}</td>
    </tr>
  );
}
