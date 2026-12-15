// Henüz başlamamış fiyatı siler. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import { failureIn, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, fiyat silinmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Fiyat bulunamadı, silinmiş olabilir. Sayfayı yenile.",
  409: "Bu fiyat başlamış, artık silinemez. Sayfayı yenile.",
  unknown: "Sonuç alınamadı. Sayfayı yenileyip fiyat geçmişine bak.",
};

// Başarılıysa null döner.
export function deletePrice(modelId: string, priceId: string) {
  const request = browserClient().DELETE("/v1/admin/models/{model_id}/prices/{price_id}", {
    params: { path: { model_id: modelId, price_id: priceId } },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return failureIn(request, FAILED);
}
