// Harcamayı ne için ödendiğine ve firmaya göre böler. Tutarlar USD mikro-cent.
// usage servisi modelin türünü ve firmasını bilmez, ikisi de katalogdan gelir.
import type { AdminModel, ModelUsage, UsageTotals } from "@codit/api-client";

import type { Provider } from "./providers";

const COUNTED = [
  "total_cost",
  "estimated_cost",
  "unknown_cost_count",
  "web_search_calls",
  "web_search_cost",
] as const;

export type Cost = Pick<UsageTotals, (typeof COUNTED)[number]>;

export const costOf = (rows: ModelUsage[]) =>
  Object.fromEntries(
    COUNTED.map((name) => [name, rows.reduce((sum, row) => sum + row[name], 0)]),
  ) as Cost;

// Dört parçanın toplamı her zaman harcamanın toplamıdır.
export function purposesOf(rows: ModelUsage[], catalog: AdminModel[]) {
  const kinds = new Map(catalog.map(({ id, kind }) => [id, kind]));
  const parts = { text: 0, media: 0, search: 0, unknown: 0 };
  for (const { model_id: id, total_cost: total, web_search_cost: search } of rows) {
    const kind = id === null ? undefined : kinds.get(id);
    const part = kind === undefined ? "unknown" : kind === "text" ? "text" : "media";
    parts[part] += total - search;
    parts.search += search;
  }
  return parts;
}

// provider null: modeli seçilmeden biten ya da modeli katalogda bulunmayan kayıtlar.
export type ProviderCost = { provider: Provider | null; cost: Cost };

// En pahalı firma üstte. Kaydı olmayan firma çıkmaz.
export function costsByProvider(rows: ModelUsage[], catalog: AdminModel[]): ProviderCost[] {
  const providers = new Map(catalog.map(({ id, provider }) => [id, provider]));
  const groups = new Map<Provider | null, ModelUsage[]>();
  for (const row of rows) {
    const provider = (row.model_id !== null && providers.get(row.model_id)) || null;
    groups.set(provider, [...(groups.get(provider) ?? []), row]);
  }
  return [...groups]
    .map(([provider, group]) => ({ provider, cost: costOf(group) }))
    .sort((one, other) => other.cost.total_cost - one.cost.total_cost);
}
