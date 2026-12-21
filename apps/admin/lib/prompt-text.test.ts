// Panelin token sayımı servisinkiyle aynı olmalı, örnekler servisin testindekilerle aynı.
import { expect, test } from "vitest";

import { budgetText, promptTokens } from "./prompt-text";

test("token sayısı servisin formülüyle hesaplanır", () => {
  expect(["a", "ab", "ç", "Merhaba\n"].map(promptTokens)).toEqual([11, 11, 11, 14]);
});

test("satır sonu sayılmadan önce tek biçime iner", () => {
  expect(promptTokens("Bir\r\nİki")).toBe(promptTokens("Bir\nİki"));
  expect(promptTokens("Bir\rİki")).toBe(promptTokens("Bir\nİki"));
});

test("pay aşılınca aşan miktar da yazılır", () => {
  expect(budgetText(120, 500)).toBe("120 / 500 token");
  expect(budgetText(1_250, 500)).toBe("1.250 / 500 token, 750 token fazla");
});
