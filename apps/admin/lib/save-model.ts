// Yeni modeli, yeni fiyatı ya da modelin değişen bilgilerini kaydeder. Tarayıcıda çalışır.
import type { Problem } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import { type Failure, TIMEOUT_MS } from "./failure";
import {
  fieldName,
  type ImageOption,
  KEYS,
  type OptionErrors,
  type OptionKey,
  UNMEASURED_IN_ACTIVE,
} from "./image-options";
import type { FieldErrors, ModelChanges, NewModel } from "./model-form";
import type { NewPrice } from "./price-form";

const FAILED: Record<number, string> = {
  401: "Oturumun bitmiş. Yazdıkların duruyor. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Model bulunamadı.",
  422: "Servis bu değerleri kabul etmedi.",
};

// Aynı değişikliği iki kez kaydetmek zarar vermez.
const MAYBE_SAVED = "Sonuç alınamadı, değişiklik kaydedilmiş olabilir. Yeniden kaydetmeyi dene.";
const MAYBE_ADDED =
  "Sonuç alınamadı, model eklenmiş olabilir. Yeniden eklemeden önce model listesine bak.";
const MAYBE_PRICED =
  "Sonuç alınamadı, fiyat eklenmiş olabilir. Yeniden eklemeden önce modelin fiyat geçmişine bak.";

// Servisin hata kodu hangi alanla ilgili?
const ERROR_OF_CODE: Record<string, FieldErrors> = {
  price_exists: { valid_from: "Aynı anda başlayan bir fiyat zaten var." },
  valid_from_in_past: { valid_from: "En az bir dakika sonrasını seç." },
  gateway_model_taken: {
    gateway_model_name:
      "Bu adı başka bir model kullanıyor. Az önce eklemeyi denediysen eklenmiş olabilir, model listesine bak.",
  },
};

const FIELDS = [
  "display_name",
  "provider",
  "gateway_model_name",
  "context_window",
  "max_output_tokens",
  "reasoning_effort",
  "capabilities",
  "input_per_mtok",
  "output_per_mtok",
  "cache_read_per_mtok",
  "cache_write_per_mtok",
  "web_search_per_call",
  "long_above_tokens",
  "long_input_per_mtok",
  "long_output_per_mtok",
  "long_cache_read_per_mtok",
  "long_cache_write_per_mtok",
  "valid_from",
] as const;

// fields: hata formdaki bir alana ait. failure: hiçbir alana ait değil.
export type NotSaved<E = FieldErrors> = { fields: E } | { failure: Failure };

// Başarılıysa null döner.
export async function saveModel(id: string, changes: ModelChanges): Promise<NotSaved | null> {
  try {
    const { error, response } = await browserClient().PATCH("/v1/admin/models/{model_id}", {
      params: { path: { model_id: id } },
      body: changes,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return response.ok ? null : notSaved(response.status, error, MAYBE_SAVED);
  } catch {
    return failed(MAYBE_SAVED);
  }
}

// Sabit adı başka bir model kullanıyorsa sonuna sırayla bu numaralar eklenir.
const LAST_CODE = 9;

// Başarılıysa yeni modelin kimliği döner.
export async function addModel(model: NewModel, copy = 1): Promise<NotSaved | { id: string }> {
  try {
    const { data, error, response } = await browserClient().POST("/v1/admin/models", {
      // Sözleşme unit alanını null ister, openapi-fetch'in türü ise null'ı kabul etmiyor.
      body: {
        ...model,
        code: copy === 1 ? model.code : `${model.code}-${copy}`,
        price: model.price as never,
      },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    // Model eklenmedi. Aynı model ikinci kez eklenecek olsaydı geçit adı buna izin vermezdi.
    if (error?.code === "model_code_taken" && copy < LAST_CODE) return addModel(model, copy + 1);
    return data ? { id: data.id } : notSaved(response.status, error, MAYBE_ADDED);
  } catch {
    return failed(MAYBE_ADDED);
  }
}

export async function addPrice(id: string, price: NewPrice): Promise<NotSaved | null> {
  try {
    const { error, response } = await browserClient().POST("/v1/admin/models/{model_id}/prices", {
      params: { path: { model_id: id } },
      // Tür sorunu addModel'dekiyle aynı.
      body: price as never,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return response.ok ? null : notSaved(response.status, error, MAYBE_PRICED);
  } catch {
    return failed(MAYBE_PRICED);
  }
}

// Tablo baştan yazılır, aynı tabloyu iki kez kaydetmek zarar vermez.
export async function saveImageOptions(
  id: string,
  rows: ImageOption[],
): Promise<NotSaved<OptionErrors> | null> {
  try {
    const { error, response } = await browserClient().PUT(
      "/v1/admin/models/{model_id}/image-options",
      {
        params: { path: { model_id: id } },
        body: { image_options: rows },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (response.ok) return null;
    const fields = optionErrors(error);
    if (Object.keys(fields).length > 0) return { fields };
    if (error?.code === "kind_mismatch")
      return failed("Bu modelin boyut tablosu panelden yazılmıyor.");
    return failed(FAILED[response.status] ?? MAYBE_SAVED, response.status === 401);
  } catch {
    return failed(MAYBE_SAVED);
  }
}

// Panel her zaman altı satırı aynı sırayla gönderir, satırın yeri servisin hatasında da aynıdır.
function optionErrors(problem: (Problem & { rows?: OptionKey[] }) | undefined): OptionErrors {
  const errors: OptionErrors = {};
  // Açık modelde ölçülmemiş satır. Panel bunu göndermeden önce de söyler, model bu arada açılmış olabilir.
  for (const { aspect, quality } of problem?.rows ?? []) {
    errors[fieldName(aspect, quality, "measured")] = UNMEASURED_IN_ACTIVE;
  }
  for (const { field } of problem?.errors ?? []) {
    const [, index, part] = /^image_options\[(\d+)\](?:\.(\w+))?$/.exec(field) ?? [];
    const key = index === undefined ? undefined : KEYS[Number(index)];
    if (!key) continue;
    // Parçası yazılmayan hata satırın kendisine ait: genişlik ve yükseklik orana uymuyor.
    const shown = PARTS.find((name) => name === part) ?? "height";
    errors[fieldName(key.aspect, key.quality, shown)] = "Servis bu değeri kabul etmedi.";
  }
  return errors;
}

const PARTS = ["width", "height", "expected_output_tokens", "measured"] as const;

function notSaved(status: number, problem: Problem | undefined, unknown: string): NotSaved {
  const fields = fieldErrors(problem);
  if (Object.keys(fields).length > 0) return { fields };
  if (problem?.code === "field_locked") {
    return failed(
      "Model bu arada açılmış, sağlayıcıdaki model adı artık değişmez. Sayfayı yenile.",
    );
  }
  return failed(FAILED[status] ?? unknown, status === 401);
}

function fieldErrors(problem: Problem | undefined): FieldErrors {
  const taken = problem && ERROR_OF_CODE[problem.code];
  if (taken) return taken;
  // Fiyat alanları "price.input_per_mtok" diye gelir.
  const invalid = problem?.errors?.map(({ field }) => field.replace(/^price\./, "")) ?? [];
  return Object.fromEntries(
    FIELDS.filter((name) => invalid.includes(name)).map((name) => [
      name,
      "Servis bu değeri kabul etmedi.",
    ]),
  );
}

function failed(text: string, signedOut = false): { failure: Failure } {
  return { failure: { text, signedOut } };
}
