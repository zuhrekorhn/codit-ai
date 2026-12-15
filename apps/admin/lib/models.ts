// Modelleri servisten okur. Sunucuda çalışır.
import type { AdminModel } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type Client = ReturnType<typeof gatewayClient>;

type LoadedModels = { status: "ready"; models: AdminModel[] } | { status: LoadFailure };
type LoadedModel = { status: "ready"; model: AdminModel } | { status: LoadFailure | "missing" };

// openapi-fetch'in türü, metin fiyatında hep null olan unit alanını düşürüyor. Gelen veride var,
// bu yüzden iki okumada da tür elle yazılır.
export async function loadModels(client: Client): Promise<LoadedModels> {
  try {
    const { data, response } = await client.GET("/v1/admin/models");
    if (data) return { status: "ready", models: data.items as AdminModel[] };
    return { status: loadFailureOf(response) };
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
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("model_load_failed", error);
    return { status: "unavailable" };
  }
}
