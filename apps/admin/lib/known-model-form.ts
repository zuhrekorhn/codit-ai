// Bilinen modelin bilgilerinden formun ilk değerlerini çıkarır. Tarayıcıda da çalışır.
import type { KnownModel } from "@codit/api-client";

// Kredi mesajdan önce en uzun cevaba göre ayrılıyor. Sağlayıcının sınırı (ör. 128.000) yazılsaydı
// her mesaj gereksiz çok kredi ayırırdı (services/model/README.md).
const MAX_OUTPUT = 16_000;
const MAX_WINDOW = 280_000;
// Pencere zam sınırını en çok bu kadar geçer. Cevabın payı çıkınca giriş zammın altında kalır.
const OVER_LONG_LIMIT = MAX_OUTPUT / 2;

export type StartingValues = {
  display_name: string;
  code: string;
  context_window: number | null;
  max_output_tokens: number | null;
};

export const bareName = (name: string) => name.slice(name.lastIndexOf("/") + 1);

// "Claude Opus 5.6", "claude-opus-5-6" ve "anthropic/claude-opus-5-6" aynı modeldir.
const sameName = (name: string) =>
  bareName(name.trim())
    .toLowerCase()
    .replace(/[\s._]+/g, "-");

export function findKnown(name: string, known: KnownModel[]) {
  const wanted = sameName(name);
  return known.find((model) => sameName(model.gateway_model_name) === wanted) ?? null;
}

export function startingValues(model: KnownModel): StartingValues {
  const bare = bareName(model.gateway_model_name);
  const limitOf = (own: number, upper: number | null) => (upper ? Math.min(own, upper) : null);
  const longAbove = model.price?.long_above_tokens;
  const window = longAbove ? Math.min(MAX_WINDOW, longAbove + OVER_LONG_LIMIT) : MAX_WINDOW;
  return {
    display_name: displayName(bare),
    code: bare.toLowerCase().replace(/[^a-z0-9]+/g, "-"),
    context_window: limitOf(window, model.max_input_tokens),
    max_output_tokens: limitOf(MAX_OUTPUT, model.max_output_tokens),
  };
}

const BRANDS: Record<string, string> = { gpt: "GPT", deepseek: "DeepSeek" };

// "gpt-6.2-sol" için "GPT-6.2 Sol", "claude-opus-5-6" için "Claude Opus 5.6".
export function displayName(bare: string) {
  return bare
    .replace(/(?<=-\d{1,2})-(?=\d{1,2}(-|$))/g, ".")
    .split("-")
    .map((word) => BRANDS[word] ?? word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ")
    .replace(/^GPT (?=\d)/, "GPT-");
}
