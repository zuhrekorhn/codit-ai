// Grafiğin eksen hesabının testleri.
import { expect, test } from "vitest";

import { axisTicks, labeledDays } from "./chart-scale";

test.each([
  [5_300_000, [0, 2_000_000, 4_000_000, 6_000_000]],
  [300, [0, 100, 200, 300]],
  [2, [0, 1, 2]],
  [0, [0]],
])("%i için eksen yuvarlak sayılarla yazılır", (highest, expected) => {
  expect(axisTicks(highest)).toEqual(expected);
});

test("ilk ve son günün altına hep tarih yazılır", () => {
  expect(labeledDays(18)).toEqual([0, 4, 9, 13, 17]);
  expect(labeledDays(92)).toEqual([0, 23, 46, 68, 91]);
  expect(labeledDays(2)).toEqual([0, 1]);
});
