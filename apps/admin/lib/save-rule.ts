// Yönlendirme kuralının modellerini değiştirir. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import { failureIn, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, kural değişmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  422: "Servis bu seçimi kabul etmedi. Model bu arada kapatılmış olabilir, sayfayı yenile.",
  // Aynı kuralı iki kez kaydetmek zarar vermez.
  unknown: "Sonuç alınamadı, kural değişmiş olabilir. Yeniden kaydetmeyi dene.",
};

export type RuleModels = { primary_model_id: string; fallback_model_id: string | null };

// Başarılıysa null döner.
export function saveRule(taskType: string, models: RuleModels) {
  const request = browserClient().PUT("/v1/admin/routing-rules/{task_type}", {
    params: { path: { task_type: taskType } },
    body: models,
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return failureIn(request, FAILED);
}
