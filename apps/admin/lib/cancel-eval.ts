// Süren sınavı durdurur. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import { failureIn, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, sınav durdurulmadı.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Sınav bulunamadı.",
  // Bitmiş sınavı durdurmak zarar vermez.
  unknown: "Sonuç alınamadı, sınav durmuş olabilir. Sayfayı yenileyip bak.",
};

// Başarılıysa null döner.
export function cancelEvalRun(id: string) {
  const request = browserClient().POST("/v1/admin/eval-runs/{run_id}/cancel", {
    params: { path: { run_id: id } },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return failureIn(request, FAILED);
}
