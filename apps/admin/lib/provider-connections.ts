// Hangi sağlayıcının API anahtarı kayıtlı. Sunucuda çalışır, anahtarın kendisi hiç gelmez.
import type { ProviderConnection } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";

// Okunamazsa null döner. Sayfa yine açılır, ama anahtar düğmeleri çıkmaz.
export async function loadConnections(
  client: ReturnType<typeof gatewayClient>,
): Promise<ProviderConnection[] | null> {
  try {
    const { data } = await client.GET("/v1/admin/providers");
    return data?.items ?? null;
  } catch (error) {
    logError("provider_connections_load_failed", error);
    return null;
  }
}
