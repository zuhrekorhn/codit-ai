// Kullanıcının göreceği modelleri okur. Sayfa açılırken sunucuda, sonra tarayıcıda çalışır.
import type { createApiClient, ModelSummary } from "@codit/api-client";
import { logError } from "@codit/bff/log";

type Client = ReturnType<typeof createApiClient>;

const TIMEOUT_MS = 10_000;

// Seçilebilen modeller, adlarına göre sıralı. null ise okunamamıştır.
export async function loadModels(client: Client): Promise<ModelSummary[] | null> {
  try {
    const { data, response } = await client.GET("/v1/models", {
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (data) return data.items.sort(byName);
    throw new Error(`models: ${response.status}`);
  } catch (error) {
    logError("model_list_failed", error);
    return null;
  }
}

function byName(a: ModelSummary, b: ModelSummary) {
  return a.display_name.localeCompare(b.display_name, "tr");
}

// Tek model. Sonradan kapatılmış model listede yoktur ama burada bulunur.
export async function loadModel(client: Client, id: string): Promise<ModelSummary | null> {
  try {
    const { data, response } = await client.GET("/v1/models/{model_id}", {
      params: { path: { model_id: id } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (data) return data;
    throw new Error(`model: ${response.status}`);
  } catch (error) {
    logError("model_load_failed", error);
    return null;
  }
}
