// Yönlendirme kuralının modellerini değiştirir. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import type { Failure } from "./failure";

// Panelin sunucusu servisin cevabını en fazla 30 saniye bekler, tarayıcı ondan önce vazgeçmez.
const TIMEOUT_MS = 35_000;

const FAILED: Record<number, string> = {
  401: "Oturumun bitmiş, kural değişmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  422: "Servis bu seçimi kabul etmedi. Model bu arada kapatılmış olabilir, sayfayı yenile.",
};

// Aynı kuralı iki kez kaydetmek zarar vermez.
const UNKNOWN = "Sonuç alınamadı, kural değişmiş olabilir. Yeniden kaydetmeyi dene.";

export type RuleModels = { primary_model_id: string; fallback_model_id: string | null };

// Başarılıysa null döner.
export async function saveRule(taskType: string, models: RuleModels): Promise<Failure | null> {
  try {
    const { response } = await browserClient().PUT("/v1/admin/routing-rules/{task_type}", {
      params: { path: { task_type: taskType } },
      body: models,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return null;
    return { text: FAILED[response.status] ?? UNKNOWN, signedOut: response.status === 401 };
  } catch {
    return { text: UNKNOWN, signedOut: false };
  }
}
