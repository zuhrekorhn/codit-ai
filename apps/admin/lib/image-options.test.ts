// Boyut tablosunun başlangıç değerlerini, form denetimini ve görselin ücretini dener.
import { expect, test } from "vitest";

import { IMAGE_OPTIONS, imageModel, price as tokenPrice } from "@/test/models";

import { imageCost, KEYS, readImageOptions, startingRows } from "./image-options";

// Tabloyu forma yazar. changes bir satırın alanlarını değiştirir, ör. {"square.low.width": "5"}.
function formOf(rows = IMAGE_OPTIONS, changes: Record<string, string | null> = {}) {
  const form = new FormData();
  for (const row of rows) {
    const key = `${row.aspect}.${row.quality}`;
    form.set(`${key}.width`, String(row.width));
    form.set(`${key}.height`, String(row.height));
    form.set(`${key}.expected_output_tokens`, String(row.expected_output_tokens));
    if (row.measured) form.set(`${key}.measured`, "on");
  }
  for (const [name, value] of Object.entries(changes)) {
    if (value === null) form.delete(name);
    else form.set(name, value);
  }
  return form;
}

test("satırlar sözleşmedeki sırayla, oran sonra kalite", () => {
  expect(KEYS.map(({ aspect, quality }) => `${aspect}.${quality}`)).toEqual([
    "square.low",
    "square.medium",
    "landscape.low",
    "landscape.medium",
    "portrait.low",
    "portrait.medium",
  ]);
});

test("kayıtlı tablo olduğu gibi başlar", () => {
  expect(startingRows(imageModel({ image_options: IMAGE_OPTIONS }))).toEqual(IMAGE_OPTIONS);
});

// #350: üç satır ölçüldü, öbür üçünün token'ı boş kalır ve ölçülmedi diye başlar.
test("boş tabloda yalnızca gpt-image-2.6-flare için #350'nin ölçümü önerilir", () => {
  const rows = startingRows(imageModel({ gateway_model_name: "openai/gpt-image-2.6-flare" }));
  const shown = rows.map((row) => [
    `${row.aspect}.${row.quality}`,
    `${row.width}x${row.height}`,
    row.expected_output_tokens,
    row.measured,
  ]);
  expect(shown).toEqual([
    ["square.low", "1024x1024", 824, true],
    ["square.medium", "1024x1024", 1449, true],
    ["landscape.low", "1536x1024", undefined, false],
    ["landscape.medium", "1536x1024", 1132, true],
    ["portrait.low", "1024x1536", undefined, false],
    ["portrait.medium", "1024x1536", undefined, false],
  ]);

  for (const row of startingRows(imageModel({ gateway_model_name: "openai/gpt-image-2.5" }))) {
    expect(row).toEqual({ aspect: row.aspect, quality: row.quality, measured: false });
  }
});

test("doğru tablo olduğu gibi okunur, token'da binlik noktası olabilir", () => {
  const form = formOf(IMAGE_OPTIONS, { "square.medium.expected_output_tokens": "1.056" });
  expect(readImageOptions(form, imageModel())).toEqual({ value: IMAGE_OPTIONS, errors: {} });
});

test.each([
  ["square.low.width", "", "square.low.width", /1 ile 8\.192 arasında/],
  ["square.low.width", "8193", "square.low.width", /1 ile 8\.192 arasında/],
  ["square.low.height", "1,5", "square.low.height", /tam sayı/],
  ["square.low.height", "1536", "square.low.height", /eşit olmalı/],
  ["landscape.low.width", "1024", "landscape.low.height", /genişlik yükseklikten büyük/],
  ["portrait.low.height", "1024", "portrait.low.height", /yükseklik genişlikten büyük/],
  ["portrait.low.expected_output_tokens", "", "portrait.low.expected_output_tokens", /Tam sayı/],
  ["portrait.low.expected_output_tokens", "0", "portrait.low.expected_output_tokens", /Tam sayı/],
])("%s = '%s' kabul edilmez", (field, value, errorField, text) => {
  const { errors } = readImageOptions(formOf(IMAGE_OPTIONS, { [field]: value }), imageModel());
  expect(Object.keys(errors)).toEqual([errorField]);
  expect(Object.values(errors)[0]).toMatch(text);
});

// Servis açık modelin tutarını bu tablodan hesaplar, tahmin olamaz.
test("açık modelde ölçülmemiş satır kaydedilmez, test modelinde kaydedilir", () => {
  const form = formOf(IMAGE_OPTIONS, { "landscape.low.measured": null });

  const active = readImageOptions(form, imageModel({ status: "active" }));
  expect(Object.keys(active.errors)).toEqual(["landscape.low.measured"]);
  expect(active.errors["landscape.low.measured"]).toMatch(/Önce modeli kapat ya da ölç/);

  const draft = readImageOptions(form, imageModel({ status: "test" }));
  expect(draft.errors).toEqual({});
  expect(draft.value[2]).toMatchObject({ aspect: "landscape", quality: "low", measured: false });
});

test("görselin ücreti çıkış token'ından hesaplanır ve yukarı yuvarlanır", () => {
  const price = imageModel().current_price;
  // 1.056 token × 30 $ / 1 milyon = 0,03168 $.
  expect(imageCost(IMAGE_OPTIONS[1]!, price)).toBe(3_168_000);
  expect(
    imageCost(
      { ...IMAGE_OPTIONS[0]!, expected_output_tokens: 1 },
      tokenPrice({ output_per_mtok: 1 }),
    ),
  ).toBe(1);
  expect(imageCost({ ...IMAGE_OPTIONS[0]!, expected_output_tokens: null }, price)).toBeNull();
});
