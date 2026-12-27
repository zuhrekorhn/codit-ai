// Kredinin ekrandaki sayıya çevrilmesinin testleri.
import { expect, test } from "vitest";

import { creditsOf, millicreditsOf } from "./credits";

test.each([
  [100, 50],
  [200, 100],
  [500, 250],
  [1000, 500],
  [2000, 1000],
  [5000, 2500],
  [10_000, 5000],
])("1 dolar %i krediyken 0,50 dolarlık hak %i kredi görünür", (rate, credits) => {
  expect(creditsOf(500_000, rate)).toBe(credits);
  expect(millicreditsOf(credits, rate)).toBe(500_000);
  expect(Number.isInteger(millicreditsOf(1, rate))).toBe(true);
});
