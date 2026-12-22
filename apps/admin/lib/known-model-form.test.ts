// Bilinen modelden çıkarılan ad, kod ve sınırların testleri.
import { expect, test } from "vitest";

import type { KnownModel } from "@codit/api-client";

import { knownModel } from "@/test/models";

import { displayName, startingValues } from "./known-model-form";

test.each([
  ["gpt-6.2-sol", "GPT-6.2 Sol"],
  ["gpt-image-2.6-flare", "GPT Image 2.6 Flare"],
  ["claude-opus-5-6", "Claude Opus 5.6"],
  ["claude-haiku-4-5-20251001", "Claude Haiku 4.5 20251001"],
  ["claude-sonnet-5", "Claude Sonnet 5"],
  ["gemini-4-helium", "Gemini 4 Helium"],
  ["deepseek-v4-pro", "DeepSeek V4 Pro"],
])("%s modelinin adı %s olur", (bare, name) => {
  expect(displayName(bare)).toBe(name);
});

test("pencere zam sınırını cevabın payından fazla geçmez", () => {
  const price = { ...knownModel().price, long_above_tokens: 100_000 } as KnownModel["price"];

  expect(startingValues(knownModel({ price }))).toMatchObject({
    context_window: 108_000,
    max_output_tokens: 16_000,
  });
});

test("sağlayıcının sınırı küçükse o yazılır, bilinmiyorsa alan boş kalır", () => {
  const small = knownModel({ max_input_tokens: 64_000, max_output_tokens: 8_192 });
  expect(startingValues(small)).toMatchObject({ context_window: 64_000, max_output_tokens: 8_192 });

  const unknown = knownModel({ max_input_tokens: null, max_output_tokens: null });
  expect(startingValues(unknown)).toMatchObject({ context_window: null, max_output_tokens: null });
});

test("kodda nokta kalmaz", () => {
  const sol = knownModel({ gateway_model_name: "openai/gpt-6.2-sol" });
  expect(startingValues(sol).code).toBe("gpt-6-2-sol");
});
