// Bir sağlayıcının modelleri ve bu ayki harcamaları.
import Link from "next/link";

import type { AdminModel, ModelUsage } from "@codit/api-client";

import { spendingOf } from "@/lib/providers";
import { ruleName } from "@/lib/rule-text";
import { tokenCountText } from "@/lib/token-count";
import { shareText, spentText } from "@/lib/usage-text";

import { StatusBadge } from "./status-badge";

// usage null ise harcama okunamadı.
type Props = { models: AdminModel[]; usage: ModelUsage[] | null };

export function ProviderModels({ models, usage }: Props) {
  return (
    <div className="overflow-hidden rounded-xl border bg-card text-card-foreground">
      <table className="w-full text-right text-sm tabular-nums">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium [&>th:first-child]:text-left">
            <th scope="col">Model</th>
            <th scope="col">Bu ay</th>
            <th scope="col" className="hidden sm:table-cell">
              İstek
            </th>
            <th scope="col" className="hidden sm:table-cell">
              Hata oranı
            </th>
            <th scope="col">Durum</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {models.map((model) => (
            <ModelRow key={model.id} model={model} usage={usage} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ModelRow({ model, usage }: { model: AdminModel; usage: Props["usage"] }) {
  const spending = usage && spendingOf(model.id, usage);
  const { request_count: requests = 0, failed_count: failed = 0 } = spending ?? {};
  return (
    <tr className="relative align-top hover:bg-muted/60 [&>td]:px-4 [&>td]:py-3">
      <th scope="row" className="px-4 py-3 text-left font-normal">
        <Link
          href={`/modeller/${model.id}`}
          className="font-medium wrap-anywhere outline-none after:absolute after:inset-0 focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50 focus-visible:after:ring-inset"
        >
          {model.display_name}
        </Link>
        {model.used_in_rules.length > 0 && (
          <p className="text-muted-foreground">
            Kullanıldığı kural: {model.used_in_rules.map(ruleName).join(", ")}
          </p>
        )}
      </th>
      <td className="whitespace-nowrap">{spending ? spentText(spending) : "Okunamadı"}</td>
      <td className="hidden sm:table-cell">{spending ? tokenCountText(requests) : "—"}</td>
      <td className="hidden sm:table-cell">{spending ? shareText(failed, requests) : "—"}</td>
      <td>
        <StatusBadge status={model.status} />
      </td>
    </tr>
  );
}
