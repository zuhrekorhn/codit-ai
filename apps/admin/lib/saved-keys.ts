// Sağlayıcının anahtarlarını tek tek ekler, değiştirir ve siler. Tarayıcıda çalışır.
import type { AdminModel, SavedProviderKey } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { TIMEOUT_MS } from "./failure";
import { BAD_SHAPE, type KeyProvider, readApiKey, refusalOf } from "./provider-key";
import { inUseText } from "./switch-provider";

// Bir sağlayıcının en çok bu kadar anahtarı olur (ADR 0010).
export const MAX_KEYS = 3;

export type KeyValues = { name?: string; api_key?: string };
export type KeyStep = "close" | "open" | "remove";
// closing: başka hiçbir açık anahtarın açmadığı modeller. Onlar da kapansın mı diye sorulur.
export type StepResult = Outcome | { closing: string[] };

const NAME_LENGTH = 40;
const BAD_NAME = `Ad 1 ile ${NAME_LENGTH} karakter arasında olmalı.`;
const UNKNOWN = {
  unknown: "Sonuç alınamadı, işlem yapılmış olabilir. Tekrar denemende sakınca yok.",
};

// Formda bulunan alanları okur: adı değiştiren pencerede anahtar alanı yoktur.
export function readValues(form: FormData): { request: KeyValues } | { errors: FieldErrors } {
  const request: KeyValues = {};
  const errors: FieldErrors = {};
  if (form.has("name")) {
    request.name = String(form.get("name")).trim();
    const { length } = [...request.name];
    if (length === 0 || length > NAME_LENGTH) errors.name = BAD_NAME;
  }
  if (form.has("api_key")) {
    const apiKey = readApiKey(form);
    if (apiKey === null) errors.api_key = BAD_SHAPE;
    else request.api_key = apiKey;
  }
  return Object.keys(errors).length > 0 ? { errors } : { request };
}

export async function addKey(
  provider: KeyProvider,
  { name = "", api_key = "" }: KeyValues,
): Promise<Outcome> {
  // Aynı istek iki kez giderse ikincisi ad kullanıldığı için reddedilir, ikinci bir kayıt açılmaz.
  return saved(provider, `${name} eklendi. Yeni mesajlarda kullanılmaya başladı.`, () =>
    browserClient().POST("/v1/admin/providers/{provider}/keys", {
      params: { path: { provider } },
      body: { name, api_key },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );
}

export async function editKey(
  provider: KeyProvider,
  key: SavedProviderKey,
  values: KeyValues,
): Promise<Outcome> {
  return saved(
    provider,
    values.api_key
      ? "Yeni anahtar kaydedildi. Hangi modelleri açtığını sayfanın altındaki tabloda görebilirsin."
      : "Ad değişti.",
    () =>
      browserClient().PATCH("/v1/admin/providers/{provider}/keys/{key_id}", {
        params: { path: { provider, key_id: key.id } },
        body: { ...values, close_models: false },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }),
  );
}

type Answer = { data?: unknown; error?: { code: string }; response: Response };

async function saved(
  provider: KeyProvider,
  done: string,
  send: () => Promise<Answer>,
): Promise<Outcome> {
  try {
    const { data, error, response } = await send();
    if (data) return { done };
    if (error?.code === "provider_key_name_taken") {
      return { errors: { name: "Bu sağlayıcının aynı adda bir anahtarı var." } };
    }
    if (error?.code === "provider_keys_full") {
      const text = `Bir sağlayıcının en çok ${MAX_KEYS} anahtarı olabilir. Önce birini sil.`;
      return { failure: { text, signedOut: false } };
    }
    if (response.status === 404) return GONE;
    return refusalOf(provider, response.status, error?.code ?? "") ?? UNKNOWN;
  } catch {
    return UNKNOWN;
  }
}

const GONE = {
  failure: { text: "Bu anahtar artık yok. Sayfayı yenile.", signedOut: false },
};
const DONE: Record<KeyStep, string> = {
  open: "Anahtar açıldı. Birlikte kapanan modeller varsa onları ayrıca açman gerekir.",
  close: "Anahtar kapatıldı. Açık başka bir anahtar varsa sohbetler onunla sürer.",
  remove:
    "Anahtar silindi. Sağlayıcının kendi panelinde hâlâ geçerli, artık kullanmayacaksan oradan da iptal et.",
};

export async function changeKey(
  provider: KeyProvider,
  key: SavedProviderKey,
  step: KeyStep,
  closeModels: boolean,
  models: AdminModel[],
): Promise<StepResult> {
  const path = { provider, key_id: key.id };
  const signal = AbortSignal.timeout(TIMEOUT_MS);
  try {
    const { data, error, response } =
      step === "remove"
        ? await browserClient().DELETE("/v1/admin/providers/{provider}/keys/{key_id}", {
            params: { path, query: { close_models: closeModels } },
            signal,
          })
        : await browserClient().PATCH("/v1/admin/providers/{provider}/keys/{key_id}", {
            params: { path },
            body: { is_active: step === "open", close_models: closeModels },
            signal,
          });
    if (data) return { done: DONE[step] };
    // Silme yeniden denenince anahtar çoktan gitmiş olabilir.
    if (response.status === 404) return GONE;
    if (error.code === "models_would_close" && "models" in error) {
      return { closing: (error.models ?? []).map(({ model_id: id }) => id) };
    }
    const used = inUseText(error, models);
    if (used) return { failure: { text: used, signedOut: false } };
    return refusalOf(provider, response.status, error.code) ?? UNKNOWN;
  } catch {
    return UNKNOWN;
  }
}
