// Dashboard'daki sayıların yazımının testleri.
import { expect, test } from "vitest";

import { usageTotals } from "@/test/usage";

import { changeText, costPerRequest, shareText, shortUsdText, spentText } from "./usage-text";

test.each([
  [0, "0,00 $"],
  [1, "0,01 $'dan az"],
  [999_999, "0,01 $'dan az"],
  [1_000_000, "0,01 $"],
  [11_500_000, "0,12 $"],
  [123_456_789_000, "1.234,57 $"],
])("%i mikro-cent iki haneli yazılır", (cost, expected) => {
  expect(shortUsdText(cost).replaceAll("\u00a0", " ")).toBe(expected);
});

test.each([
  [11_900_000, 0, "0,12 $"],
  // "En az" derken yukarı yuvarlanmaz.
  [11_900_000, 1, "En az 0,11 $"],
  [340_000, 1, "En az 0,0034 $"],
  [99_955, 1, "En az 0,00099 $"],
  [7, 1, "En az 0,00000007 $"],
  [0, 1, "Bilinmiyor"],
  [0, 0, "0,00 $"],
])("%i mikro-cent, tutarı eksik %i kayıtla", (total_cost, unknown_cost_count, expected) => {
  const text = spentText(usageTotals({ total_cost, unknown_cost_count }));
  expect(text.replaceAll("\u00a0", " ")).toBe(expected);
});

test("istek başına tutar yönetici denemelerini saymaz", () => {
  const totals = usageTotals({ total_cost: 1_000, admin_cost: 400, request_count: 4 });
  expect(costPerRequest(totals)).toBe(150);
  expect(costPerRequest(usageTotals({ admin_count: 1, admin_cost: 400, total_cost: 400 }))).toBe(
    null,
  );
});

test("oran ve değişim, bölünemeyen durumda yüzde uydurmaz", () => {
  expect(shareText(10, 108)).toBe("%9,3");
  expect(shareText(0, 0)).toBe("—");
  expect(changeText(150, 100)).toBe("%50 arttı");
  expect(changeText(50, 100)).toBe("%50 azaldı");
  expect(changeText(5, 0)).toBe("arttı");
  expect(changeText(5, 5)).toBe("değişmedi");
});
