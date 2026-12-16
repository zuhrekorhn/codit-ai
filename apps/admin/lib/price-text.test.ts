// Fiyatın ekranda nasıl yazıldığını dener.
import { expect, test } from "vitest";

import { TOKEN_PRICE } from "@/test/models";

import { priceText, shortPriceText, usdText } from "./price-text";

// Dar ekranda $ işareti tutardan ayrılıp alt satıra düşmez.
const withFixedSpace = (text: string) => text.replaceAll(" $", "\u00a0$");

test.each([
  [0, "0,00 $"],
  [300_000_000, "3,00 $"],
  [350_000_000, "3,50 $"],
  // Küçük fiyat yuvarlanmaz, yoksa admin yanlış fiyat görürdü.
  [3_750_000, "0,0375 $"],
  [1, "0,00000001 $"],
  [150_000_000_000, "1.500,00 $"],
  [123_456_789_012_345, "1.234.567,89012345 $"],
])("%d mikro-cent: %s", (amount, text) => {
  expect(usdText(amount)).toBe(withFixedSpace(text));
});

test("metin modelinin giriş ve çıkış fiyatı ayrı yazılır", () => {
  expect(shortPriceText(TOKEN_PRICE)).toBe(withFixedSpace("3,00 $ / 15,00 $"));
  expect(priceText(TOKEN_PRICE)).toBe(
    withFixedSpace("Okuma ücreti 3,00 $, yazma ücreti 15,00 $ (1 milyon token)"),
  );
});

test.each([
  ["image", "0,04 $ (görsel başına)"],
  ["video_second", "0,04 $ (saniye başına)"],
] as const)("%s fiyatı birimiyle yazılır", (unit, text) => {
  const price = { ...TOKEN_PRICE, input_per_mtok: null, output_per_mtok: null };

  expect(priceText({ ...price, unit, unit_price: 4_000_000 })).toBe(withFixedSpace(text));
  expect(shortPriceText({ ...price, unit, unit_price: 4_000_000 })).toBe(withFixedSpace(text));
});
