// Henüz başlamamış fiyatı siler. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import type { Failure } from "./failure";

// Panelin sunucusu servisin cevabını en fazla 30 saniye bekler, tarayıcı ondan önce vazgeçmez.
const TIMEOUT_MS = 35_000;

const FAILED: Record<number, string> = {
  401: "Oturumun bitmiş, fiyat silinmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Fiyat bulunamadı, silinmiş olabilir. Sayfayı yenile.",
  409: "Bu fiyat başlamış, artık silinemez. Sayfayı yenile.",
};

const UNKNOWN = "Sonuç alınamadı. Sayfayı yenileyip fiyat geçmişine bak.";

// Başarılıysa null döner.
export async function deletePrice(modelId: string, priceId: string): Promise<Failure | null> {
  try {
    const { response } = await browserClient().DELETE(
      "/v1/admin/models/{model_id}/prices/{price_id}",
      {
        params: { path: { model_id: modelId, price_id: priceId } },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (response.ok) return null;
    return { text: FAILED[response.status] ?? UNKNOWN, signedOut: response.status === 401 };
  } catch {
    return { text: UNKNOWN, signedOut: false };
  }
}
