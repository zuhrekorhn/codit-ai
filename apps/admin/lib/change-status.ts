// Modeli açar ya da kapatır. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import type { Failure } from "./failure";
import { ruleName } from "./rule-text";

// Panelin sunucusu servisin cevabını en fazla 30 saniye bekler, tarayıcı ondan önce vazgeçmez.
const TIMEOUT_MS = 35_000;

const FAILED: Record<number, string> = {
  401: "Oturumun bitmiş, model değişmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Model bulunamadı.",
};

const UNKNOWN = "Sonuç alınamadı. Sayfayı yenileyip modelin durumuna bak.";

export type StatusChange = "activate" | "deactivate";

export const CHANGE_RULES_FIRST = "Kapatmadan önce Kurallar sayfasında yerine başka bir model seç.";

function inUseText(rules: string[]) {
  return `Bu model şu kurallarda kullanılıyor: ${rules.map(ruleName).join(", ")}. ${CHANGE_RULES_FIRST}`;
}

// Başarılıysa null döner.
export async function changeStatus(id: string, change: StatusChange): Promise<Failure | null> {
  const options = {
    params: { path: { model_id: id } },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  };
  try {
    const { error, response } =
      change === "activate"
        ? await browserClient().POST("/v1/admin/models/{model_id}/activate", options)
        : await browserClient().POST("/v1/admin/models/{model_id}/deactivate", options);
    if (response.ok) return null;
    const rules = error && "used_in_rules" in error ? error.used_in_rules : null;
    if (Array.isArray(rules)) return { text: inUseText(rules), signedOut: false };
    return { text: FAILED[response.status] ?? UNKNOWN, signedOut: response.status === 401 };
  } catch {
    return { text: UNKNOWN, signedOut: false };
  }
}
