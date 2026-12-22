// Okumadaki kararı kaydeder ve okumayı bitirir. Tarayıcıda çalışır.
import type { EvalDecision, EvalReadingItem } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import { failureIn, TIMEOUT_MS } from "./failure";

export const CHOICES: Record<EvalReadingItem["kind"], { decision: EvalDecision; name: string }[]> =
  {
    pair: [
      { decision: "left", name: "A daha iyi" },
      { decision: "equal", name: "Eşit" },
      { decision: "right", name: "B daha iyi" },
    ],
    fact: [
      { decision: "correct", name: "Doğru" },
      { decision: "wrong", name: "Yanlış" },
      { decision: "unknown", name: "Bilmediğini söylüyor" },
    ],
  };

const FINISHED = "Bu okuma bitirilmiş, kararlar artık değişmez. Sayfayı yenile.";
const DECIDE_FAILED = {
  401: "Oturumun bitmiş, karar kaydedilmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  409: FINISHED,
  // Aynı kararı yeniden göndermek zarar vermez.
  unknown: "Karar kaydedilemedi. Yeniden dene.",
};
const FINISH_FAILED = {
  401: "Oturumun bitmiş, okuma bitirilmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  409: "Kararı verilmemiş cevap var. Sayfayı yenile.",
  unknown: "Sonuç alınamadı, okuma bitmiş olabilir. Yeniden dene.",
};

// İkisi de başarılıysa null döner.
export function decideReading(id: string, itemId: string, decision: EvalDecision) {
  const request = browserClient().PUT("/v1/admin/eval-readings/{reading_id}/decisions/{item_id}", {
    params: { path: { reading_id: id, item_id: itemId } },
    body: { decision },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return failureIn(request, DECIDE_FAILED);
}

export function finishReading(id: string) {
  const request = browserClient().POST("/v1/admin/eval-readings/{reading_id}/finish", {
    params: { path: { reading_id: id } },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return failureIn(request, FINISH_FAILED);
}
