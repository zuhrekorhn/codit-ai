// İstek kaydının ekrandaki yazılarının testleri.
import { expect, test } from "vitest";

import { usageRequest } from "@/test/usage";

import { costOf, durationText, resultOf, whoText } from "./request-text";

const plain = (text: string) => text.replaceAll("\u00a0", " ");

test.each([
  ["kesin tutar", { cost: 1_230_000 }, "0,0123 $", undefined],
  ["çok küçük tutar", { cost: 9_999 }, "0,0001 $'dan az", undefined],
  ["tahmin", { cost: 165_000, estimated_cost: 165_000 }, "0,0017 $", "tahmini"],
  ["kısmen tahmin", { cost: 165_000, estimated_cost: 5_000 }, "0,0017 $", "bir kısmı tahmini"],
  ["ücretsiz", { cost: 0 }, "Ücretsiz", undefined],
  ["bilinmeyen", { cost: 0, cost_notes: ["cost_unknown"] }, "Bilinmiyor", "sağlayıcı bildirmedi"],
  [
    "eksik",
    { cost: 165_000, cost_notes: ["cost_unknown"] },
    "En az 0,0016 $",
    "bir kısmı bilinmiyor",
  ],
  [
    "metinden sayılan ve düşünmesi bilinmeyen",
    { cost: 165_000, estimated_cost: 165_000, cost_notes: ["counted_text", "cost_unknown"] },
    "En az 0,0016 $",
    "tahmini, düşünme payı eksik",
  ],
  [
    "bir parçası tahmin, bir parçası bilinmeyen",
    { cost: 165_000, estimated_cost: 5_000, cost_notes: ["failed_attempt", "cost_unknown"] },
    "En az 0,0016 $",
    "bir kısmı tahmini, bir kısmı bilinmiyor",
  ],
  // Yeniden denenen isteğin tutarı kesin olabilir.
  ["yeniden deneme", { cost: 10_000, cost_notes: ["failed_attempt"] }, "0,0001 $", undefined],
])("tutar: %s", (_, changes, amount, note) => {
  const text = costOf(usageRequest(changes));
  expect([plain(text.amount), text.note]).toEqual([amount, note]);
});

test.each([
  ["stop", "Cevaplandı"],
  ["cancelled", "Durduruldu"],
  ["length", "Uzunluk sınırında kesildi"],
  ["content_filter", "Sağlayıcı içeriği engelledi"],
] as const)("biten istek: %s", (finish_reason, name) => {
  expect(resultOf(usageRequest({ finish_reason })).name).toBe(name);
});

test.each([
  ["timeout", "Cevap süre sınırını aştı"],
  ["yeni_kod", "yeni_kod"],
])("hatanın nedeni yazar: %s", (error_code, reason) => {
  const failed = usageRequest({ status: "failed", finish_reason: null, error_code });
  expect(resultOf(failed)).toEqual({ tone: "danger", name: "Hata", reason });
});

test.each([
  [null, "—"],
  [850, "850 ms"],
  [2_400, "2,4 sn"],
  [59_960, "1 dk 0 sn"],
  [125_000, "2 dk 5 sn"],
])("süre: %s", (milliseconds, text) => {
  expect(plain(durationText(milliseconds))).toBe(text);
});

test("görsel isteğinin kimden geldiği türüyle yazılır", () => {
  expect(whoText(usageRequest({ source: "media" }))).toBe("Üye, görsel");
  expect(whoText(usageRequest({ origin: "trial" }))).toBe("Misafir");
});
