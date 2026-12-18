// Dashboard'un tarih aralığının testleri.
import { expect, test } from "vitest";

import { istanbulDay, rangeText, readRange } from "./date-range";

const TODAY = "2026-12-18";
const days = (query: Parameters<typeof readRange>[0], today = TODAY) => {
  const chosen = readRange(query, today);
  if ("error" in chosen) return chosen.error;
  const { range, previous } = chosen;
  return [range.from, range.to, previous.from, previous.to].join(" ");
};

test("gün Türkiye'de gece yarısı değişir", () => {
  expect(istanbulDay(new Date("2026-12-18T20:59:59Z"))).toBe("2026-12-18");
  expect(istanbulDay(new Date("2026-12-18T21:00:00Z"))).toBe("2026-12-19");
});

test("bu ay, geçen ayın aynı sayıda günüyle karşılaştırılır", () => {
  expect(days({})).toBe("2026-12-01 2026-12-18 2026-11-01 2026-11-18");
  expect(days({ aralik: "olmayan" })).toBe(days({ aralik: "bu-ay" }));
  // Şubat daha kısa, karşılaştırma mart ayına taşmaz.
  expect(days({}, "2027-03-31")).toBe("2027-03-01 2027-03-31 2027-02-01 2027-02-28");
  expect(days({}, "2027-01-01")).toBe("2027-01-01 2027-01-01 2026-12-01 2026-12-01");
});

test("diğer hazır aralıklar hemen önceki dönemle karşılaştırılır", () => {
  expect(days({ aralik: "7-gun" })).toBe("2026-12-12 2026-12-18 2026-12-05 2026-12-11");
  expect(days({ aralik: "30-gun" })).toBe("2026-11-19 2026-12-18 2026-10-20 2026-11-18");
  expect(days({ aralik: "gecen-ay" })).toBe("2026-11-01 2026-11-30 2026-10-01 2026-10-31");
  expect(days({ aralik: "gecen-ay" }, "2027-01-31")).toBe(
    "2026-12-01 2026-12-31 2026-11-01 2026-11-30",
  );
});

test("elle yazılan tarihler kendilerinden önceki aynı uzunlukla karşılaştırılır", () => {
  expect(days({ baslangic: "2026-12-10", bitis: "2026-12-12" })).toBe(
    "2026-12-10 2026-12-12 2026-12-07 2026-12-09",
  );
  // Servisin kabul ettiği en uzun aralık 92 gün.
  expect(days({ baslangic: "2026-09-18", bitis: TODAY })).toMatch(/^2026-09-18/);
});

test.each([
  [{ baslangic: "2026-09-17", bitis: TODAY }, /En fazla 92 gün/],
  [{ baslangic: "2026-12-12", bitis: "2026-12-10" }, /bitişten sonra/],
  [{ baslangic: "2026-12-10", bitis: "2026-12-19" }, /bugünden sonra/],
  [{ baslangic: "2026-12-10" }, /tarihini seç/],
  [{ baslangic: "", bitis: "" }, /tarihini seç/],
  [{ baslangic: "2026-02-31", bitis: "2026-03-01" }, /tarihini seç/],
  [{ baslangic: ["2026-12-10", "2026-12-11"], bitis: TODAY }, /tarihini seç/],
])("uygun olmayan tarih nedeniyle birlikte reddedilir: %o", (query, reason) => {
  expect(days(query)).toMatch(reason);
});

test("aralık kısa ve okunur yazılır", () => {
  expect(rangeText({ from: "2026-12-01", to: "2026-12-18" })).toMatch(
    /^1\s?[–-]\s?18 Aralık 2026$/,
  );
  expect(rangeText({ from: TODAY, to: TODAY })).toBe("18 Aralık 2026");
});
