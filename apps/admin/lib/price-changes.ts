// Bakılması gereken fiyat değişikliklerini servisten okur. Sunucuda çalışır.
import type { PriceChange } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";

// lastCheckedAt: fiyatların listeyle en son karşılaştırıldığı an.
export type PriceChanges = {
  changes: PriceChange[];
  lastCheckedAt: string | null;
  // Fiyatı listede bulunamayan modeller.
  unlisted: { model_id: string; model_name: string }[];
};

// Okunamazsa null döner, Dashboard'un kalanı yine görünür.
export async function loadPriceChanges(
  client: ReturnType<typeof gatewayClient>,
): Promise<PriceChanges | null> {
  try {
    const { data, response } = await client.GET("/v1/admin/price-changes");
    if (!data) throw new Error(`price-changes: ${response.status}`);
    return {
      changes: data.items as PriceChange[],
      lastCheckedAt: data.last_checked_at,
      unlisted: data.unlisted_models,
    };
  } catch (error) {
    logError("price_changes_load_failed", error);
    return null;
  }
}
