// Modele deneme isteği gönderir ve sonucu ekranda yazılacak cümleye çevirir. Tarayıcıda çalışır.
import type { AdminModel } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { Failure } from "./failure";
import { spendingText } from "./spending-text";

// Servis modeli 20 saniye, panelin sunucusu da cevabı en fazla 30 saniye bekler. Tarayıcı onlardan
// önce vazgeçseydi asıl sonuç kaybolurdu.
const TIMEOUT_MS = 40_000;

// isRejected: model isteği kabul etmedi. Ayarı desteklemeyen model böyle cevap verir.
// spending: denemenin tutarını anlatan yazı. Servis sonuç dönmediyse null, nedeni text'te yazar.
export type Tried =
  | { ok: true; answer: string; latencyMs: number; spending: string }
  | ({ ok: false; isRejected: boolean; spending: string | null } & Failure);

// Modelin kendi hatası. Adları sözleşmedeki TryResult.error'dan gelir.
const MODEL_ERRORS: Record<string, string> = {
  unknown_model: "LiteLLM ya da sağlayıcı bu model adını tanımıyor.",
  auth_failed: "Sağlayıcı API anahtarını kabul etmedi. LiteLLM'deki anahtarı kontrol et.",
  rate_limited: "Sağlayıcının hız sınırı doldu. Biraz sonra yeniden dene.",
  rejected: "Sağlayıcı isteği reddetti.",
  timeout: "Model zamanında cevap vermedi.",
  provider_error: "Sağlayıcı hata verdi ya da cevap yarıda kaldı.",
};

// Modele hiç gidilmeyen durumlar.
const NOT_TRIED: Record<number, string> = {
  401: "Oturumun bitmiş, model denenmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Model bulunamadı.",
  503: "Şu an LiteLLM'e ulaşılamıyor, model denenmedi. Biraz sonra yeniden dene.",
};

const UNKNOWN =
  "Sonuç alınamadı, ama deneme modele gitmiş olabilir. Gerçek modelde her deneme ücretlidir.";

// effort verilmezse model kayıtlı ayarıyla, null verilirse ayarsız denenir.
export async function tryModel(
  id: string,
  effort?: AdminModel["reasoning_effort"],
): Promise<Tried> {
  try {
    const { data, response } = await browserClient().POST("/v1/admin/models/{model_id}/try", {
      params: { path: { model_id: id } },
      body: effort === undefined ? undefined : { reasoning_effort: effort },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (!data) return failed(NOT_TRIED[response.status] ?? UNKNOWN, response.status === 401);
    const spending = spendingText(data);
    if (data.error === null) {
      return { ok: true, answer: data.answer ?? "", latencyMs: data.latency_ms, spending };
    }
    const text = MODEL_ERRORS[data.error] ?? "Model denenirken bir hata oldu.";
    return { ...failed(text), isRejected: data.error === "rejected", spending };
  } catch {
    return failed(UNKNOWN);
  }
}

function failed(text: string, signedOut = false) {
  return { ok: false as const, isRejected: false, spending: null, text, signedOut };
}
