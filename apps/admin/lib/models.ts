// Modelleri servisten okur. Sunucuda çalışır.
import type { AdminModel } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";

// signed-out ve forbidden: panel kullanıcıyı içeri aldı, ama servis token'ı kabul etmedi.
// Örneğin Keycloak'a ulaşılamadığı için token yenilenememiş olabilir.
export type LoadedModels =
  | { status: "ready"; models: AdminModel[] }
  | { status: "signed-out" | "forbidden" | "unavailable" };

export async function loadModels(client: ReturnType<typeof gatewayClient>): Promise<LoadedModels> {
  try {
    const { data, response } = await client.GET("/v1/admin/models");
    // openapi-fetch'in türü, metin fiyatında hep null olan unit alanını düşürüyor. Gelen veride var.
    if (data) return { status: "ready", models: data.items as AdminModel[] };
    if (response.status === 401) return { status: "signed-out" };
    if (response.status === 403) return { status: "forbidden" };
    throw new Error(`models: ${response.status}`);
  } catch (error) {
    logError("models_load_failed", error);
    return { status: "unavailable" };
  }
}
