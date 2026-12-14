// Ekleme ve düzenleme formlarında yazılanları denetler. Asıl denetimi yine servis yapar, buradaki
// denetim admin hatayı beklemeden görsün diye var.
import type { AdminModel, PriceAmounts } from "@codit/api-client";

import { type PriceFieldName, readTokenPrice } from "./price-form";

// Panelin bildiği yetenekler. Modelde başka bir yetenek varsa olduğu gibi korunur.
export const CAPABILITIES = {
  vision: "Görsel okuma (vision)",
  tools: "Araç kullanma (tools)",
  long_context: "Uzun bağlam (long_context)",
};

export const isKnownCapability = (name: string) => Object.hasOwn(CAPABILITIES, name);

// Metin modeli sunan sağlayıcılar. fal yalnızca görsel ve video modeli sunuyor.
export const PROVIDERS = ["anthropic", "openai", "google", "deepseek"] as const;

// Formdaki alanların adı sözleşmedekiyle aynıdır, servisin hatası böylece kendi alanını bulur.
export type FieldName =
  | "code"
  | "display_name"
  | "provider"
  | "gateway_model_name"
  | "context_window"
  | "max_output_tokens"
  | "valid_from"
  | PriceFieldName;
export type FieldErrors = Partial<Record<FieldName, string>>;

export type ModelChanges = {
  display_name?: string;
  gateway_model_name?: string;
  context_window?: number;
  max_output_tokens?: number;
  capabilities?: string[];
};

export type NewModel = Required<ModelChanges> & {
  code: string;
  provider: (typeof PROVIDERS)[number];
  gateway: "litellm";
  kind: "text";
  price: PriceAmounts;
};

const MAX_TOKENS = 2 ** 31 - 1; // sözleşmedeki alanın veritabanı sınırı
const EMPTY = "Bu alanı boş bırakma.";
const NOT_A_NUMBER = "Tam sayı yaz, örneğin 128.000.";

// Düzenleme: value yalnızca değişen alanları taşır.
export function readForm(form: FormData, model: AdminModel) {
  const errors: FieldErrors = {};
  const written: ModelChanges = { display_name: textOf(form, "display_name", errors) };
  // Geçit adı kilitliyse formda alanı yoktur.
  if (form.has("gateway_model_name")) {
    written.gateway_model_name = textOf(form, "gateway_model_name", errors);
  }
  if (model.kind === "text") Object.assign(written, tokensOf(form, errors));

  const value: ModelChanges = Object.fromEntries(
    Object.entries(written).filter(([name, now]) => now !== model[name as keyof ModelChanges]),
  );
  const capabilities = [
    ...capabilitiesOf(form),
    ...model.capabilities.filter((name) => !isKnownCapability(name)),
  ];
  if (!hasSameItems(capabilities, model.capabilities)) value.capabilities = capabilities;
  return { value, errors };
}

// Ekleme: errors doluysa value eksiktir ve gönderilmez.
export function readNewModel(form: FormData) {
  const errors: FieldErrors = {};
  const code = textOf(form, "code", errors);
  if (code && !/^[a-z0-9][a-z0-9-]*$/.test(code)) {
    errors.code = "Yalnızca küçük harf, rakam ve tire kullan, tireyle başlama. Türkçe harf olmaz.";
  }
  const { price, errors: priceErrors } = readTokenPrice(form);
  const value = {
    code,
    display_name: textOf(form, "display_name", errors),
    provider: textOf(form, "provider", errors),
    gateway: "litellm",
    gateway_model_name: textOf(form, "gateway_model_name", errors),
    kind: "text",
    capabilities: capabilitiesOf(form),
    ...tokensOf(form, errors),
    price,
  } as NewModel;
  return { value, errors: { ...errors, ...priceErrors } };
}

function textOf(form: FormData, name: FieldName, errors: FieldErrors) {
  const value = String(form.get(name) ?? "").trim();
  if (!value) errors[name] = EMPTY;
  return value;
}

const capabilitiesOf = (form: FormData) => form.getAll("capabilities").map(String);

function tokensOf(form: FormData, errors: FieldErrors) {
  const window = tokenCount(form.get("context_window"));
  const output = tokenCount(form.get("max_output_tokens"));
  if (window === undefined) errors.context_window = NOT_A_NUMBER;
  if (output === undefined) errors.max_output_tokens = NOT_A_NUMBER;
  else if (window !== undefined && output >= window) {
    errors.max_output_tokens = "Bağlam penceresinden küçük olmalı.";
  }
  return { context_window: window, max_output_tokens: output };
}

// "128000" ve "128.000" kabul edilir. Nokta yalnızca binlikleri ayırabilir.
function tokenCount(value: FormDataEntryValue | null) {
  const text = String(value ?? "").trim();
  if (!/^(\d+|\d{1,3}(\.\d{3})+)$/.test(text)) return undefined;
  const count = Number(text.replaceAll(".", ""));
  return count >= 1 && count <= MAX_TOKENS ? count : undefined;
}

function hasSameItems(first: string[], second: string[]) {
  return first.length === second.length && first.every((item) => second.includes(item));
}
