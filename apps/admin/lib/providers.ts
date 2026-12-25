// Modelleri ve harcamalarını sağlayıcıya göre toplar. Servislerde sağlayıcıya göre bir özet yok.
import type { AdminModel, ModelUsage, ProviderConnection } from "@codit/api-client";

export type Provider = AdminModel["provider"];

// Kartların sırası. Bunların anahtarı panelden girilir.
const MAIN: Provider[] = ["openai", "anthropic", "google", "deepseek"];
// Anahtarı panelden girilmeyenler.
const OTHERS: Provider[] = ["fal"];

const COUNTED = ["total_cost", "unknown_cost_count", "request_count", "failed_count"] as const;

export type Spending = Pick<ModelUsage, (typeof COUNTED)[number]>;

export type ProviderSummary = {
  provider: Provider;
  // Pasif modeller sondadır, diğerleri katalogdaki sırasındadır.
  models: AdminModel[];
  activeCount: number;
  // Harcama okunamadıysa null.
  spending: Spending | null;
  // Anahtarı kayıtlı mı. Okunamadıysa ya da anahtarı panelden girilmiyorsa null.
  connection: ProviderConnection | null;
};

// usage null ise harcama, connections null ise anahtarlar okunamadı.
export function providerSummary(
  provider: Provider,
  catalog: AdminModel[],
  usage: ModelUsage[] | null,
  connections: ProviderConnection[] | null,
): ProviderSummary {
  const own = catalog.filter((model) => model.provider === provider);
  const models = [...own.filter(isOpen), ...own.filter((model) => !isOpen(model))];
  const ids = new Set(models.map(({ id }) => id));
  return {
    provider,
    models,
    activeCount: models.filter(({ status }) => status === "active").length,
    spending: usage && total(usage.filter(({ model_id: id }) => id !== null && ids.has(id))),
    connection: connections?.find((item) => item.provider === provider) ?? null,
  };
}

// Ne modeli ne anahtarı olan sağlayıcının kartı çıkmaz, o "Sağlayıcı ekle" listesindedir.
export function providerSummaries(
  catalog: AdminModel[],
  usage: ModelUsage[] | null,
  connections: ProviderConnection[] | null,
) {
  return [...MAIN, ...OTHERS]
    .map((provider) => providerSummary(provider, catalog, usage, connections))
    .filter(({ models, connection }) => models.length > 0 || connection?.is_connected);
}

const isOpen = (model: AdminModel) => model.status !== "inactive";

// Harcaması olmayan modelin sayıları 0'dır.
export const spendingOf = (id: string, usage: ModelUsage[]) =>
  total(usage.filter(({ model_id }) => model_id === id));

const total = (rows: ModelUsage[]) =>
  Object.fromEntries(
    COUNTED.map((name) => [name, rows.reduce((sum, row) => sum + row[name], 0)]),
  ) as Spending;
