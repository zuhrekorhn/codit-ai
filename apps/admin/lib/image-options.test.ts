// Görselin boyut tablosundan hesaplanan ücretini dener.
import { expect, test } from "vitest";

import { IMAGE_OPTIONS, imageModel, price as tokenPrice } from "@/test/models";

import { imageCost } from "./image-options";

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
