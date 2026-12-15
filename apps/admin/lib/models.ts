// Modelleri servisten okur. Sunucuda çalışır.
import type { AdminModel } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";

type Client = ReturnType<typeof gatewayClient>;

// signed-out ve forbidden: panel kullanıcıyı içeri aldı, ama servis token'ı kabul etmedi.
// Örneğin Keycloak'a ulaşılamadığı için token yenilenememiş olabilir.
export type LoadFailure = "signed-out" | "forbidden" | "unavailable";

type LoadedModels = { status: "ready"; models: AdminModel[] } | { status: LoadFailure };
type LoadedModel = { status: "ready"; model: AdminModel } | { status: LoadFailure | "missing" };

// openapi-fetch'in türü, metin fiyatında hep null olan unit alanını düşürüyor. Gelen veride var,
// bu yüzden iki okumada da tür elle yazılır.
export async function loadModels(client: Client): Promise<LoadedModels> {
  try {
    const { data, response } = await client.GET("/v1/admin/models");
    if (data) return { status: "ready", models: data.items as AdminModel[] };
    return { status: failureOf(response) };
  } catch (error) {
    logError("models_load_failed", error);
    return { status: "unavailable" };
  }
}

export async function loadModel(client: Client, id: string): Promise<LoadedModel> {
  try {
    const { data, response } = await client.GET("/v1/admin/models/{model_id}", {
      params: { path: { model_id: id } },
    });
    if (data) return { status: "ready", model: data as AdminModel };
    // 422: adresteki kimlik bir UUID değil.
    if ([404, 422].includes(response.status)) return { status: "missing" };
    return { status: failureOf(response) };
  } catch (error) {
    logError("model_load_failed", error);
    return { status: "unavailable" };
  }
}

export function failureOf({ status }: Response): LoadFailure {
  if (status === 401) return "signed-out";
  if (status === 403) return "forbidden";
  throw new Error(`status: ${status}`);
}
