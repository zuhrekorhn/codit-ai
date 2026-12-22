// Ekleme ve düzenleme formlarında yazılanları denetler. Asıl denetimi yine servis yapar, buradaki
// denetim admin hatayı beklemeden görsün diye var.
import type { AdminModel, PriceAmounts } from "@codit/api-client";

import { codeOf } from "./known-model-form";
import { UNSET_EFFORT } from "./model-text";
import { type PriceFieldName, readTokenPrice } from "./price-form";
import { NOT_A_TOKEN_COUNT, tokenCount } from "./token-count";

// Panelin bildiği yetenekler. Modelde başka bir yetenek varsa olduğu gibi korunur.
export const CAPABILITIES = {
  vision: "Görsel okuma (vision)",
  tools: "Araç kullanma (tools)",
  long_context: "Uzun bağlam (long_context)",
  web_search: "İnternette arama (web_search)",
};

export const isKnownCapability = (name: string) => Object.hasOwn(CAPABILITIES, name);

// Metin modeli sunan sağlayıcılar. fal yalnızca görsel ve video modeli sunuyor.
export const PROVIDERS = ["anthropic", "openai", "google", "deepseek"] as const;
// LiteLLM'den geçen, token başına ücretlenen görsel modelinin sağlayıcısı. fal'ın görseli görsel
// başına ücretlenir, form onu henüz eklemiyor.
export const IMAGE_PROVIDERS = ["openai"] as const;
// Fiyat listeden dolduysa ve ikinci kaynakla aynı değilse formda PRICE_FILLED bulunur. O zaman
// PRICE_CHECKED işaretlenmeden kaydedilmez. PRICE_WAITING: karşılaştırma henüz bitmedi.
export const PRICE_FILLED = "price_filled";
export const PRICE_WAITING = "waiting";
export const PRICE_CHECKED = "price_checked";
export type NewModelKind = "text" | "image";

// Formdaki alanların adı sözleşmedekiyle aynıdır, servisin hatası böylece kendi alanını bulur.
export type FieldName =
  | "display_name"
  | "provider"
  | "gateway_model_name"
  | "context_window"
  | "max_output_tokens"
  | "reasoning_effort"
  | "capabilities"
  | "valid_from"
  | typeof PRICE_CHECKED
  | PriceFieldName;
export type FieldErrors = Partial<Record<FieldName, string>>;

export type ModelChanges = {
  display_name?: string;
  gateway_model_name?: string;
  context_window?: number;
  max_output_tokens?: number;
  reasoning_effort?: AdminModel["reasoning_effort"];
  capabilities?: string[];
};

// Görsel modelinde token sınırı, düşünme ayarı ve yetenek yoktur, servis bunlar dolu gelirse reddeder.
export type NewModel = {
  code: string;
  display_name: string;
  provider: (typeof PROVIDERS)[number];
  gateway: "litellm";
  gateway_model_name: string;
  kind: NewModelKind;
  capabilities: string[];
  context_window: number | null;
  max_output_tokens: number | null;
  reasoning_effort: AdminModel["reasoning_effort"];
  price: PriceAmounts;
};

const EMPTY = "Bu alanı boş bırakma.";

// Düzenleme: value yalnızca değişen alanları taşır.
export function readForm(form: FormData, model: AdminModel) {
  const errors: FieldErrors = {};
  const written: ModelChanges = { display_name: textOf(form, "display_name", errors) };
  // Geçit adı kilitliyse formda alanı yoktur.
  if (form.has("gateway_model_name")) {
    written.gateway_model_name = textOf(form, "gateway_model_name", errors);
  }
  if (model.kind === "text") {
    Object.assign(written, tokensOf(form, errors), { reasoning_effort: effortOf(form) });
  }

  const value: ModelChanges = Object.fromEntries(
    Object.entries(written).filter(([name, now]) => now !== model[name as keyof ModelChanges]),
  );
  const capabilities = [
    ...capabilitiesOf(form),
    ...model.capabilities.filter((name) => !isKnownCapability(name)),
  ];
  if (!hasSameItems(capabilities, model.capabilities)) {
    value.capabilities = capabilities;
    const problem = searchProblem(capabilities, model.provider, model.current_price);
    if (problem) errors.capabilities = problem;
  }
  // "Dene" modelin kayıtlı adını kullanır, yeni adla deneyemez.
  if (value.gateway_model_name && value.reasoning_effort !== undefined) {
    errors.reasoning_effort =
      "Önce yeni model adını kaydet, sonra bu ayarı değiştir. Deneme, modelin kayıtlı adıyla yapılıyor.";
  }
  return { value, errors };
}

// Ekleme: errors doluysa value eksiktir ve gönderilmez.
export function readNewModel(form: FormData) {
  const errors: FieldErrors = {};
  const kind: NewModelKind = form.get("kind") === "image" ? "image" : "text";
  const name = textOf(form, "gateway_model_name", errors);
  // Sabit ad sorulmaz, modelin adından çıkarılır.
  const code = codeOf(name);
  if (name && !code) errors.gateway_model_name = "Modelin adını sağlayıcıdaki gibi yaz.";
  const { price, errors: priceErrors } = readTokenPrice(form);
  const value = {
    code,
    display_name: textOf(form, "display_name", errors),
    provider: textOf(form, "provider", errors),
    gateway: "litellm",
    gateway_model_name: name,
    kind,
    ...(kind === "text" ? textLimitsOf(form, errors) : NO_TEXT_LIMITS),
    price,
  } as NewModel;
  const problem = price && searchProblem(value.capabilities, value.provider, price);
  if (problem) errors.capabilities = problem;
  if (form.has(PRICE_FILLED) && !form.has(PRICE_CHECKED)) {
    errors[PRICE_CHECKED] =
      form.get(PRICE_FILLED) === PRICE_WAITING
        ? "Fiyat karşılaştırılıyor. Birkaç saniye sonra yeniden kaydet."
        : "Fiyatı resmi sayfayla karşılaştırıp bu kutuyu işaretle.";
  }
  return { value, errors: { ...errors, ...priceErrors } };
}

// Aramayı yalnızca OpenAI'ın modelinde ve ücreti girilmişse açabiliriz (ADR 0017).
function searchProblem(capabilities: string[], provider: string, price: PriceAmounts) {
  if (!capabilities.includes("web_search")) return null;
  if (provider !== "openai")
    return "İnternette arama şimdilik yalnızca OpenAI modellerinde açılır.";
  if (price.web_search_per_call == null) {
    return "İnternette aramayı açmak için önce modelin fiyatına arama ücretini gir.";
  }
  return null;
}

const NO_TEXT_LIMITS = {
  capabilities: [],
  context_window: null,
  max_output_tokens: null,
  reasoning_effort: null,
};

function textLimitsOf(form: FormData, errors: FieldErrors) {
  if (!form.get("reasoning_effort")) errors.reasoning_effort = "Bir seçenek seç.";
  return {
    capabilities: capabilitiesOf(form),
    ...tokensOf(form, errors),
    reasoning_effort: effortOf(form),
  };
}

function textOf(form: FormData, name: FieldName, errors: FieldErrors) {
  const value = String(form.get(name) ?? "").trim();
  if (!value) errors[name] = EMPTY;
  return value;
}

const capabilitiesOf = (form: FormData) => form.getAll("capabilities").map(String);

// Belirtilmedi düzenlemede boş, eklemede UNSET_EFFORT olarak gelir. Servise ikisinde de null gider.
function effortOf(form: FormData) {
  const value = form.get("reasoning_effort");
  return (value && value !== UNSET_EFFORT ? value : null) as AdminModel["reasoning_effort"];
}

function tokensOf(form: FormData, errors: FieldErrors) {
  const window = tokenCount(form.get("context_window"));
  const output = tokenCount(form.get("max_output_tokens"));
  if (window === undefined) errors.context_window = NOT_A_TOKEN_COUNT;
  if (output === undefined) errors.max_output_tokens = NOT_A_TOKEN_COUNT;
  else if (window !== undefined && output >= window) {
    errors.max_output_tokens = "Bağlam penceresinden küçük olmalı.";
  }
  return { context_window: window, max_output_tokens: output };
}

function hasSameItems(first: string[], second: string[]) {
  return first.length === second.length && first.every((item) => second.includes(item));
}
