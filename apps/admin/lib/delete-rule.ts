// Yönlendirme kuralını siler, kuralın işi durur. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import { failureIn, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, kural kapanmadı.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Bu kural zaten kapatılmış. Sayfayı yenile.",
  unknown: "Sonuç alınamadı, kural kapanmış olabilir. Sayfayı yenileyip bak.",
};

// Başarılıysa null döner.
export function deleteRule(taskType: string) {
  const request = browserClient().DELETE("/v1/admin/routing-rules/{task_type}", {
    params: { path: { task_type: taskType } },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return failureIn(request, FAILED);
}
