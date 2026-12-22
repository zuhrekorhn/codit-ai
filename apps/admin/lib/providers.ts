// Modelleri ve harcamalarını sağlayıcıya göre toplar. Servislerde sağlayıcıya göre bir özet yok.
import type { AdminModel, ModelUsage } from "@codit/api-client";

export type Provider = AdminModel["provider"];

// Kartların sırası. Modeli olmasa da kartı görünenler.
const MAIN: Provider[] = ["openai", "anthropic", "google", "deepseek"];
// Yalnızca modeli varsa görünür.
const OTHERS: Provider[] = ["fal"];

const COUNTED = ["total_cost", "unknown_cost_count", "request_count", "failed_count"] as const;

export type Spending = Pick<ModelUsage, (typeof COUNTED)[number]>;

export type ProviderSummary = {
  provider: Provider;
  models: AdminModel[];
  activeCount: number;
  // Harcama okunamadıysa null.
  spending: Spending | null;
};

// usage null ise harcama okunamadı.
export function providerSummary(
  provider: Provider,
  catalog: AdminModel[],
  usage: ModelUsage[] | null,
): ProviderSummary {
  const models = catalog.filter((model) => model.provider === provider);
  const ids = new Set(models.map(({ id }) => id));
  return {
    provider,
    models,
    activeCount: models.filter(({ status }) => status === "active").length,
    spending: usage && total(usage.filter(({ model_id: id }) => id !== null && ids.has(id))),
  };
}

export function providerSummaries(catalog: AdminModel[], usage: ModelUsage[] | null) {
  const used = new Set(catalog.map(({ provider }) => provider));
  return [...MAIN, ...OTHERS.filter((provider) => used.has(provider))].map((provider) =>
    providerSummary(provider, catalog, usage),
  );
}

// Harcaması olmayan modelin sayıları 0'dır.
export const spendingOf = (id: string, usage: ModelUsage[]) =>
  total(usage.filter(({ model_id }) => model_id === id));

const total = (rows: ModelUsage[]) =>
  Object.fromEntries(
    COUNTED.map((name) => [name, rows.reduce((sum, row) => sum + row[name], 0)]),
  ) as Spending;
