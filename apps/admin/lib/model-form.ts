// Düzenleme formunda yazılanları denetler ve değişen alanları bulur. Asıl denetimi yine servis
// yapar, buradaki denetim admin hatayı beklemeden görsün diye var.
import type { AdminModel } from "@codit/api-client";

// Panelin bildiği yetenekler. Modelde başka bir yetenek varsa olduğu gibi korunur.
export const CAPABILITIES = {
  vision: "Görsel okuma (vision)",
  tools: "Araç kullanma (tools)",
  long_context: "Uzun bağlam (long_context)",
};

export const isKnownCapability = (name: string) => Object.hasOwn(CAPABILITIES, name);

// Formdaki alanların adı sözleşmedekiyle aynıdır, servisin hatası böylece kendi alanını bulur.
export type FieldName =
  "display_name" | "gateway_model_name" | "context_window" | "max_output_tokens";
export type FieldErrors = Partial<Record<FieldName, string>>;

export type ModelChanges = {
  display_name?: string;
  gateway_model_name?: string;
  context_window?: number;
  max_output_tokens?: number;
  capabilities?: string[];
};

const MAX_TOKENS = 2 ** 31 - 1; // sözleşmedeki alanın veritabanı sınırı
const EMPTY = "Bu alanı boş bırakma.";
const NOT_A_NUMBER = "Tam sayı yaz, örneğin 128.000.";

export function readForm(form: FormData, model: AdminModel) {
  const changes: ModelChanges = {};
  const errors: FieldErrors = {};

  for (const field of ["display_name", "gateway_model_name"] as const) {
    // Geçit adı kilitliyse formda alanı yoktur.
    if (!form.has(field)) continue;
    const value = String(form.get(field)).trim();
    if (!value) errors[field] = EMPTY;
    else if (value !== model[field]) changes[field] = value;
  }

  if (model.kind === "text") {
    const window = tokenCount(form.get("context_window"));
    const output = tokenCount(form.get("max_output_tokens"));
    if (window === null) errors.context_window = NOT_A_NUMBER;
    else if (window !== model.context_window) changes.context_window = window;
    if (output === null) errors.max_output_tokens = NOT_A_NUMBER;
    else if (window !== null && output >= window) {
      errors.max_output_tokens = "Bağlam penceresinden küçük olmalı.";
    } else if (output !== model.max_output_tokens) changes.max_output_tokens = output;
  }

  const chosen = form.getAll("capabilities").map(String);
  const capabilities = [
    ...chosen,
    ...model.capabilities.filter((name) => !isKnownCapability(name)),
  ];
  if (!hasSameItems(capabilities, model.capabilities)) changes.capabilities = capabilities;

  return { changes, errors };
}

// "128000" ve "128.000" kabul edilir. Nokta yalnızca binlikleri ayırabilir.
function tokenCount(value: FormDataEntryValue | null) {
  const text = String(value ?? "").trim();
  if (!/^(\d+|\d{1,3}(\.\d{3})+)$/.test(text)) return null;
  const count = Number(text.replaceAll(".", ""));
  return count >= 1 && count <= MAX_TOKENS ? count : null;
}

function hasSameItems(first: string[], second: string[]) {
  return first.length === second.length && first.every((item) => second.includes(item));
}
