// Fiyatı ekranda dolar olarak yazar. Servis USD mikro-cent gönderir, 1 dolar 100.000.000 eder.
import type { PriceAmounts } from "@codit/api-client";

import { tokenCountText } from "./token-count";

export const MICRO_CENTS_PER_USD = BigInt(100_000_000);

// Tutar ile $ arasındaki bölünmez boşluk (\u00a0) ikisini aynı satırda tutar.
// Bölme tam sayıyla yapılır ve sonuç yuvarlanmaz. Çok küçük fiyatlar da olduğu gibi görünür.
export function usdText(microCents: number) {
  const amount = BigInt(microCents);
  const whole = (amount / MICRO_CENTS_PER_USD).toLocaleString("tr-TR");
  const digits = (amount % MICRO_CENTS_PER_USD).toString().padStart(8, "0");
  return `${whole},${digits.replace(/0{1,6}$/, "")}\u00a0$`;
}

// Forma yazılacak hali. Form binlik noktasını ve $ işaretini kabul etmez.
export const usdInput = (microCents: number) => usdText(microCents).replace(/[^\d,]/g, "");

export function priceText(price: PriceAmounts) {
  if (price.unit !== null) return shortPriceText(price);
  const { input_per_mtok: input, output_per_mtok: output } = price;
  return `Okuma ücreti ${usdText(input)}, yazma ücreti ${usdText(output)} (1 milyon token)`;
}

// Tablodaki hali. Metin modelinde hangi tutarın okuma, hangisinin yazma ücreti olduğunu sütun başlığı yazar.
export function shortPriceText(price: PriceAmounts) {
  if (price.unit !== null) {
    const unit = price.unit === "image" ? "görsel başına" : "saniye başına";
    return `${usdText(price.unit_price)} (${unit})`;
  }
  return `${usdText(price.input_per_mtok)} / ${usdText(price.output_per_mtok)}`;
}

export const searchPriceText = (perCall: number) => `İnternette arama başına ${usdText(perCall)}`;

// Uzun girişte uygulanan zamlı fiyat. Modelin zammı yoksa null.
export function longPriceText(price: PriceAmounts) {
  const { long_above_tokens: limit, long_input_per_mtok: input } = price;
  const { long_output_per_mtok: output } = price;
  if (limit == null || input == null || output == null) return null;
  const cache = (amount?: number | null) => (amount == null ? "yok" : usdText(amount));
  return [
    `Giriş ${tokenCountText(limit)} token'ı geçince okuma ${usdText(input)}`,
    `yazma ${usdText(output)}`,
    `önbellekten okuma ${cache(price.long_cache_read_per_mtok)}`,
    `önbelleğe yazma ${cache(price.long_cache_write_per_mtok)}`,
  ].join(", ");
}
