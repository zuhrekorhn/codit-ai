// Anahtarların harcaması. Sunucuda çalışır. Okunamazsa null döner, tablo yine açılır.
import type { KeyUsage } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { DateRange } from "./date-range";

export async function loadKeyUsage(
  client: ReturnType<typeof gatewayClient>,
  range: DateRange,
): Promise<KeyUsage[] | null> {
  try {
    const { data } = await client.GET("/v1/admin/usage/keys", { params: { query: range } });
    return data?.items ?? null;
  } catch (error) {
    logError("key_usage_load_failed", error);
    return null;
  }
}
