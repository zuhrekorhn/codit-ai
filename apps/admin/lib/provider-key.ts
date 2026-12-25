// Sağlayıcının API anahtarını kaydeder ya da siler. Tarayıcıda çalışır.
import type { AdminModel, ProviderConnection } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { TIMEOUT_MS } from "./failure";
import { PROVIDER_TEXT } from "./model-text";
import { inUseText } from "./switch-provider";

export type KeyProvider = ProviderConnection["provider"];
export type NewKey = { provider: KeyProvider; apiKey: string };

// Servis de aynı biçimi ister (contracts/openapi/model.yaml, ProviderKeyInput).
const KEY_SHAPE = /^[A-Za-z0-9._-]{16,512}$/;
export const BAD_SHAPE = "Bu bir API anahtarına benzemiyor. Anahtarı baştan sona kopyala.";
export const SIGNED_OUT = { text: "Oturumun bitmiş, hiçbir şey değişmedi.", signedOut: true };
export const FORBIDDEN = { text: "Bu hesabın yönetim paneline yetkisi yok.", signedOut: false };

export function readKey(form: FormData): { request: NewKey } | { errors: FieldErrors } {
  const apiKey = readApiKey(form);
  if (apiKey === null) return { errors: { api_key: BAD_SHAPE } };
  return { request: { provider: form.get("provider") as KeyProvider, apiKey } };
}

// Bir anahtara benzemiyorsa null döner.
export function readApiKey(form: FormData): string | null {
  const apiKey = String(form.get("api_key") ?? "").trim();
  return KEY_SHAPE.test(apiKey) ? apiKey : null;
}

export async function saveKey({ provider, apiKey }: NewKey): Promise<Outcome> {
  const name = PROVIDER_TEXT[provider];
  const unknown = {
    unknown: "Sonuç alınamadı, anahtar kaydedilmiş olabilir. Tekrar denemende sakınca yok.",
  };
  try {
    const { data, error, response } = await browserClient().PUT(
      "/v1/admin/providers/{provider}/key",
      {
        params: { path: { provider } },
        body: { api_key: apiKey },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (data) return { done: `${name} anahtarı kabul etti, anahtar kaydedildi.` };
    return refusalOf(provider, response.status, error.code) ?? unknown;
  } catch {
    return unknown;
  }
}

// Kaydedilmeyen anahtarın nedeni. Bilinmeyen bir hataysa null döner.
export function refusalOf(provider: KeyProvider, status: number, code: string): Outcome | null {
  const name = PROVIDER_TEXT[provider];
  if (status === 401) return { failure: SIGNED_OUT };
  if (status === 403) return { failure: FORBIDDEN };
  if (code === "provider_key_rejected") {
    const text = `${name} bu anahtarı kabul etmedi, kaydedilmedi. Doğru sağlayıcıyı seçtiğinden ve anahtarın iptal edilmediğinden emin ol.`;
    return { errors: { api_key: text } };
  }
  if (code === "provider_key_already_saved") {
    return { errors: { api_key: `Bu anahtar ${name} için zaten kayıtlı. Başka bir anahtar gir.` } };
  }
  if (code === "provider_unreachable") {
    const text = `${name} şu an cevap vermiyor. Anahtarı deneyemediğim için kaydetmedim, biraz sonra yeniden dene.`;
    return { failure: { text, signedOut: false } };
  }
  return status === 422 ? { errors: { api_key: BAD_SHAPE } } : null;
}

export async function removeKey(provider: KeyProvider, models: AdminModel[]): Promise<Outcome> {
  const name = PROVIDER_TEXT[provider];
  const unknown = {
    unknown: "Sonuç alınamadı. Modeller kapanmış, anahtar silinmemiş olabilir. Tekrar dene.",
  };
  try {
    const { data, error, response } = await browserClient().DELETE(
      "/v1/admin/providers/{provider}/key",
      { params: { path: { provider } }, signal: AbortSignal.timeout(TIMEOUT_MS) },
    );
    if (data) {
      const closed = data.changed.length > 0 ? `${data.changed.length} model kapatıldı ve ` : "";
      return {
        done: `${closed}anahtar silindi. Anahtar ${name} tarafında hâlâ geçerli, artık kullanmayacaksan oradan da iptal et.`,
      };
    }
    if (response.status === 401) return { failure: SIGNED_OUT };
    if (response.status === 403) return { failure: FORBIDDEN };
    const used = inUseText(error, models);
    return used ? { failure: { text: used, signedOut: false } } : unknown;
  } catch {
    return unknown;
  }
}
