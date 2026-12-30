// Kullanıcı raporunu kimin indirdiğini işlem geçmişine yazar. Sunucuda çalışır.
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { DateRange } from "./date-range";

// Kayıt yazıldıysa true döner. Kişiyi account token'dan bilir.
export async function recordDownload(
  client: ReturnType<typeof gatewayClient>,
  { from, to }: DateRange,
): Promise<boolean> {
  try {
    const { response } = await client.POST("/v1/admin/account/report-downloads", {
      body: { from, to },
    });
    if (!response.ok) throw new Error(`report download: ${response.status}`);
    return true;
  } catch (error) {
    logError("report_download_not_recorded", error);
    return false;
  }
}
