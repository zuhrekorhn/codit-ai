// Modeli açar ya da kapatır. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import { type Failure, failureOf, TIMEOUT_MS } from "./failure";
import { optionText } from "./image-options";
import { ruleName } from "./rule-text";

const FAILED = {
  401: "Oturumun bitmiş, model değişmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Model bulunamadı.",
  unknown: "Sonuç alınamadı. Sayfayı yenileyip modelin durumuna bak.",
};

export type StatusChange = "activate" | "deactivate";

export const CHANGE_RULES_FIRST =
  "Kapatmadan önce Yönlendirme kuralları sayfasında yerine başka bir model seç.";

function inUseText(rules: string[]) {
  return `Bu model şu kurallarda kullanılıyor: ${rules.map(ruleName).join(", ")}. ${CHANGE_RULES_FIRST}`;
}

// Servis görselin tutarını boyut tablosundan hesaplar, açık modelde tahmin olamaz.
function incompleteText(rows: Parameters<typeof optionText>[0][]) {
  return `Boyut tablosu açmaya hazır değil. Eksik ya da ölçülmemiş satırlar: ${rows.map(optionText).join("; ")}. Önce tabloyu tamamla.`;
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
    const rows = error && "rows" in error ? error.rows : null;
    if (Array.isArray(rows)) return { text: incompleteText(rows), signedOut: false };
    return failureOf(response.status, FAILED);
  } catch {
    return { text: FAILED.unknown, signedOut: false };
  }
}
