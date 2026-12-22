// Fiyat alanına yazılan doların mikro-cent'e çevrilmesini dener.
import { expect, test } from "vitest";

import { readTokenPrice } from "./price-form";
import { usdText } from "./price-text";

function read(values: Record<string, string>) {
  const form = new FormData();
  const all = { input_per_mtok: "3", output_per_mtok: "15", ...values };
  for (const [name, value] of Object.entries(all)) form.set(name, value);
  return readTokenPrice(form);
}

test("boş önbellek fiyatı null gider, 0 yazılırsa 0 gider", () => {
  const price = {
    input_per_mtok: 300_000_000,
    output_per_mtok: 1_500_000_000,
    cache_read_per_mtok: null,
    cache_write_per_mtok: 0,
    web_search_per_call: null,
    unit: null,
    unit_price: null,
  };

  expect(read({ cache_read_per_mtok: " ", cache_write_per_mtok: "0" })).toEqual({ price });
});

test.each([
  ["3,5", 350_000_000],
  [" 0,0375 ", 3_750_000],
  ["0,00000001", 1],
  // Ondalık sayıyla (float) çarpılsaydı bu ikisi 1 eksik ya da fazla çıkabilirdi.
  ["0,29", 29_000_000],
  ["1234567,89012345", 123_456_789_012_345],
  ["90071992,54740991", Number.MAX_SAFE_INTEGER],
])("%s dolar: %d mikro-cent", (text, amount) => {
  expect(read({ input_per_mtok: text })).toMatchObject({ price: { input_per_mtok: amount } });
  // Ekranda yazan tutar da aynı sayıya döner.
  const shown = usdText(amount).replace(/[^\d,]/g, "");
  expect(read({ input_per_mtok: shown })).toMatchObject({ price: { input_per_mtok: amount } });
});

test.each([
  ["", /boş bırakma/],
  ["3.50", /virgül/],
  // 1.500 bin beş yüz mü, bir buçuk mu belli değil.
  ["1.500", /virgül/],
  ["-1", /Dolar tutarı yaz/],
  ["3,", /Dolar tutarı yaz/],
  ["3 $", /Dolar tutarı yaz/],
  ["1e3", /Dolar tutarı yaz/],
  ["0,000000001", /en fazla 8 basamak/],
  ["90071992,54740992", /çok yüksek/],
])("'%s' kabul edilmez", (text, error) => {
  expect(read({ input_per_mtok: text })).toEqual({
    errors: { input_per_mtok: expect.stringMatching(error) },
  });
});

test("her yanlış alanın hatası ayrı döner", () => {
  const { errors } = read({ output_per_mtok: "", cache_write_per_mtok: "x" });

  expect(Object.keys(errors ?? {})).toEqual(["output_per_mtok", "cache_write_per_mtok"]);
});

const LONG = {
  has_long_input: "on",
  long_above_tokens: "272.000",
  long_input_per_mtok: "6",
  long_output_per_mtok: "22,5",
  long_cache_read_per_mtok: "0,6",
  long_cache_write_per_mtok: "",
};

test("zam işaretliyse sınırı ve zamlı fiyatlar da okunur", () => {
  expect(read(LONG).price).toMatchObject({
    input_per_mtok: 300_000_000,
    long_above_tokens: 272_000,
    long_input_per_mtok: 600_000_000,
    long_output_per_mtok: 2_250_000_000,
    long_cache_read_per_mtok: 60_000_000,
    long_cache_write_per_mtok: null,
  });
});

test("zam işaretli değilse zamlı fiyat gönderilmez", () => {
  const { price } = read({ ...LONG, has_long_input: "" });

  expect(Object.keys(price ?? {}).filter((name) => name.startsWith("long_"))).toEqual([]);
});

test("zam işaretliyse sınır, okuma ve yazma ücreti boş bırakılamaz", () => {
  const empty = { long_above_tokens: "", long_input_per_mtok: "", long_output_per_mtok: "" };

  expect(read({ ...LONG, ...empty }).errors).toEqual({
    long_above_tokens: expect.stringMatching(/Tam sayı yaz/),
    long_input_per_mtok: expect.stringMatching(/boş bırakma/),
    long_output_per_mtok: expect.stringMatching(/boş bırakma/),
  });
});
