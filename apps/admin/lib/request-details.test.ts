// Satırın ayrıntısındaki yazıların testleri.
import { expect, test } from "vitest";

import { usageRequest } from "@/test/usage";

import { costNoteText } from "./cost-notes";
import { detailsOf } from "./request-details";

const details = (changes: Parameters<typeof usageRequest>[0]) =>
  Object.fromEntries(
    detailsOf(usageRequest(changes), (id) => `Model ${id}`).map(({ label, value }) => [
      label,
      value.replaceAll("\u00a0", " "),
    ]),
  );

test("sıradan isteğin token sayıları ve tam tutarı yazar", () => {
  expect(details({ cost: 1_234_567, reasoning_tokens: 15 })).toEqual({
    "Modeli seçen": "Kurallar",
    "Yedeğe geçiş": "Olmadı",
    "Düşünme ayarı": "Belirtilmedi ya da bilinmiyor",
    "Giriş token'ı": "100",
    "Çıkış token'ı": "20 (15 düşünme)",
    "Tam tutar": "0,01234567 $",
  });
});

test("yedeğe geçiş, önbellek, düşünme ayarı ve tutarın parçaları yazar", () => {
  const request = details({
    selection_mode: "manual",
    requested_model_id: "a",
    fallback_from_model_id: "a",
    model_id: "b",
    reasoning_effort: "low",
    input_tokens: 5_000,
    cached_input_tokens: 3_000,
    cache_write_tokens: 1_000,
    cost: 200_000,
    estimated_cost: 50_000,
    platform_cost: 80_000,
    fallback_from_cost: 30_000,
    cost_notes: ["cost_unknown"],
  });
  expect(request).toEqual({
    "Modeli seçen": "Kullanıcı",
    "Kullanıcının seçtiği model": "Model a",
    "Yedeğe geçiş": "Model a hata verdi, yedeğe geçildi",
    "Düşünme ayarı": "Kısa",
    "Giriş token'ı": "5.000 (3.000 önbellekten okundu, 1.000 önbelleğe yazıldı)",
    "Çıkış token'ı": "20 (düşünme payı bilinmiyor)",
    "Tam tutar": "En az 0,002 $",
    "Tahmini kısım": "0,0005 $",
    "İlk modelin payı": "0,0003 $",
    "Kullanıcıdan alınmayan kısım": "0,0008 $",
  });
});

test("web araması yapıldıysa sayısı ve ücreti yazar", () => {
  expect(details({ web_search_calls: 2, web_search_cost: 2_000_000 })).toMatchObject({
    "Web araması": "2 arama, 0,02 $",
  });
});

test("bilinmeyen sayılar 0 gibi görünmez", () => {
  const request = details({
    input_tokens: null,
    output_tokens: null,
    cost: 0,
    cost_notes: ["cost_unknown"],
  });
  expect(request).toMatchObject({
    "Giriş token'ı": "Bilinmiyor",
    "Çıkış token'ı": "Bilinmiyor",
    "Tam tutar": "Bilinmiyor",
  });
});

test("tanınmayan ayar ve not olduğu gibi yazar", () => {
  expect(details({ reasoning_effort: "ultra" })["Düşünme ayarı"]).toBe("ultra");
  expect(costNoteText("yeni_not")).toBe("yeni_not");
});
