// Forma dolar olarak yazılan token fiyatını servisin istediği USD mikro-cent'e çevirir.
import type { PriceAmounts } from "@codit/api-client";

import { MICRO_CENTS_PER_USD } from "./price-text";
import { NOT_A_TOKEN_COUNT, tokenCount } from "./token-count";

// Alanların adı sözleşmedekiyle aynı.
const FIELDS = [
  { name: "input_per_mtok", isRequired: true },
  { name: "output_per_mtok", isRequired: true },
  { name: "cache_read_per_mtok", isRequired: false },
  { name: "cache_write_per_mtok", isRequired: false },
  { name: "web_search_per_call", isRequired: false },
] as const;

// Uzun girişte zamlanan fiyat. Formda yalnızca LONG_INPUT işaretliyse okunur.
export const LONG_INPUT = "has_long_input";
const LONG_FIELDS = [
  { name: "long_input_per_mtok", isRequired: true },
  { name: "long_output_per_mtok", isRequired: true },
  { name: "long_cache_read_per_mtok", isRequired: false },
  { name: "long_cache_write_per_mtok", isRequired: false },
] as const;

type AmountName = (typeof FIELDS | typeof LONG_FIELDS)[number]["name"];
export type PriceFieldName = AmountName | "long_above_tokens";
export type PriceErrors = Partial<Record<PriceFieldName, string>>;

type Read =
  { price: PriceAmounts; errors?: undefined } | { price?: undefined; errors: PriceErrors };

export function readTokenPrice(form: FormData): Read {
  const amounts: Partial<Record<PriceFieldName, number | null>> = {};
  const errors: PriceErrors = {};
  const hasLongInput = form.get(LONG_INPUT) === "on";
  if (hasLongInput) {
    const limit = tokenCount(form.get("long_above_tokens"));
    if (limit === undefined) errors.long_above_tokens = NOT_A_TOKEN_COUNT;
    else amounts.long_above_tokens = limit;
  }
  for (const { name, isRequired } of hasLongInput ? [...FIELDS, ...LONG_FIELDS] : FIELDS) {
    const text = String(form.get(name) ?? "").trim();
    // Sağlayıcı önbellek fiyatı vermiyorsa alan boş kalır. 0 ise "ücretsiz" demektir.
    if (!text && !isRequired) {
      amounts[name] = null;
      continue;
    }
    const amount = microCents(text);
    if (typeof amount === "string") errors[name] = amount;
    else amounts[name] = amount;
  }
  if (Object.keys(errors).length > 0) return { errors };
  return { price: { ...amounts, unit: null, unit_price: null } as PriceAmounts };
}

export type NewPrice = PriceAmounts & { valid_from?: string };

// Yeni fiyat formu. errors doluysa value eksiktir ve gönderilmez.
// valid_from yoksa fiyatı servis bir dakika sonra başlatır.
export function readNewPrice(form: FormData) {
  const { price, errors: priceErrors } = readTokenPrice(form);
  const value = { ...price } as NewPrice;
  const errors: PriceErrors & { valid_from?: string } = { ...priceErrors };
  if (form.get("start") !== "later") return { value, errors };

  // Tarih yarım yazılırsa tarayıcı alanı boş gönderir.
  const start = String(form.get("valid_from") ?? "");
  if (!start) errors.valid_from = "Tarihi ve saati seç.";
  // Türkiye saati yaz kış UTC+3.
  else value.valid_from = `${start}:00+03:00`;
  return { value, errors };
}

// Yazı geçersizse hatayı döner. Hesap tam sayıyla yapılır, ondalık sayı (float) tutarı kaydırırdı.
export function microCents(text: string): number | string {
  if (!text) return "Bu alanı boş bırakma.";
  if (text.includes(".")) return "Nokta kullanma, ondalığı virgülle ayır. Örneğin 3,50.";
  const [, whole, decimals = ""] = /^(\d+)(?:,(\d+))?$/.exec(text) ?? [];
  if (whole === undefined) return "Dolar tutarı yaz, örneğin 3,50.";
  if (decimals.length > 8) return "Virgülden sonra en fazla 8 basamak yaz.";
  const amount = BigInt(whole) * MICRO_CENTS_PER_USD + BigInt(decimals.padEnd(8, "0"));
  // JavaScript bundan büyük tam sayıları JSON'a doğru yazamaz.
  if (amount > BigInt(Number.MAX_SAFE_INTEGER)) return "Bu tutar çok yüksek.";
  return Number(amount);
}
