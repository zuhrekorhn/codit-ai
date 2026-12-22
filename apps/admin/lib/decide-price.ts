// Fiyat değişikliğine verilen cevabı gönderir. Tarayıcıda çalışır.
import type { PriceChange } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import { failureIn, TIMEOUT_MS } from "./failure";

// seen: "Gördüm". apply: yeni fiyat kaydedilir. reject: eski fiyat kalır.
export type PriceAnswer = "seen" | "apply" | "reject";

const FAILED = {
  401: "Oturumun bitmiş, cevabın kaydedilmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Bu değişiklik bulunamadı.",
  409: "Fiyat bilgisi sen bakarken değişmiş. Sayfayı yenileyip yeniden bak.",
  422: "Bu fiyat modele uymuyor. Modelin sayfasından elle ekle.",
  unknown: "Sonuç alınamadı, cevabın kaydedilmiş olabilir. Sayfayı yenileyip bak.",
};

// Başarılıysa null döner. Servis, ekranda görünen sürüm değiştiyse cevabı kabul etmez.
export function answerPriceChange({ id, version }: PriceChange, answer: PriceAnswer) {
  const options = {
    params: { path: { change_id: id } },
    body: { version },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  };
  const client = browserClient();
  const send = {
    seen: () => client.POST("/v1/admin/price-changes/{change_id}/seen", options),
    apply: () => client.POST("/v1/admin/price-changes/{change_id}/apply", options),
    reject: () => client.POST("/v1/admin/price-changes/{change_id}/reject", options),
  };
  return failureIn(send[answer](), FAILED);
}
