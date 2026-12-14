// Modelin fiyat geçmişini okur. Sunucuda çalışır.
import type { Price } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";

// null: okunamadı. Modelin sayfası yine açılır, yalnızca geçmiş görünmez.
export async function loadPrices(
  client: ReturnType<typeof gatewayClient>,
  modelId: string,
): Promise<Price[] | null> {
  try {
    const { data, response } = await client.GET("/v1/admin/models/{model_id}/prices", {
      params: { path: { model_id: modelId } },
    });
    // Tür neden elle yazılıyor, lib/models.ts anlatıyor.
    if (data) return data.items as Price[];
    throw new Error(`status: ${response.status}`);
  } catch (error) {
    logError("prices_load_failed", error);
    return null;
  }
}
