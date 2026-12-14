// Modelin değişen bilgilerini kaydeder. Tarayıcıda çalışır.
import type { Problem } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { Failure } from "./failure";
import type { FieldErrors, FieldName, ModelChanges } from "./model-form";

// Panelin sunucusu servisin cevabını en fazla 30 saniye bekler, tarayıcı ondan önce vazgeçmez.
const TIMEOUT_MS = 35_000;

const FAILED: Record<number, string> = {
  401: "Oturumun bitmiş. Yazdıkların duruyor. Yeni sekmede giriş yap, sonra burada yeniden kaydet.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Model bulunamadı.",
  422: "Servis bu değerleri kabul etmedi.",
};

// Aynı değişikliği iki kez kaydetmek zarar vermez.
const UNKNOWN = "Sonuç alınamadı, değişiklik kaydedilmiş olabilir. Yeniden kaydetmeyi dene.";

const FIELDS: FieldName[] = [
  "display_name",
  "gateway_model_name",
  "context_window",
  "max_output_tokens",
];

// fields: hata formdaki bir alana ait. failure: hiçbir alana ait değil.
export type NotSaved = { fields: FieldErrors } | { failure: Failure };

// Başarılıysa null döner.
export async function saveModel(id: string, changes: ModelChanges): Promise<NotSaved | null> {
  try {
    const { error, response } = await browserClient().PATCH("/v1/admin/models/{model_id}", {
      params: { path: { model_id: id } },
      body: changes,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return null;
    const fields = fieldErrors(error);
    if (Object.keys(fields).length > 0) return { fields };
    if (error?.code === "field_locked") {
      return failed("Model bu arada açılmış, geçit adı artık değişmez. Sayfayı yenile.");
    }
    return failed(FAILED[response.status] ?? UNKNOWN, response.status === 401);
  } catch {
    return failed(UNKNOWN);
  }
}

function fieldErrors(problem: Problem | undefined): FieldErrors {
  if (problem?.code === "gateway_model_taken") {
    return { gateway_model_name: "Bu geçit adını başka bir model kullanıyor." };
  }
  const invalid = problem?.errors?.map(({ field }) => field) ?? [];
  return Object.fromEntries(
    FIELDS.filter((name) => invalid.includes(name)).map((name) => [
      name,
      "Servis bu değeri kabul etmedi.",
    ]),
  );
}

function failed(text: string, signedOut = false): NotSaved {
  return { failure: { text, signedOut } };
}
