// Testlerin kullandığı örnek sınav ve cevap.
import type { EvalAnswer, EvalRun } from "@codit/api-client";

export const COUNTS = {
  asking: 0,
  correct: 127,
  wrong: 28,
  unknown: 1,
  review: 4,
  blind: 40,
  failed: 0,
};

export const evalRun = (changes: Partial<EvalRun> = {}): EvalRun => ({
  id: "r1",
  eval_set: "tr-general-v1",
  model_id: "m1",
  reasoning_effort: "low",
  system_prompt_version: "v6",
  status: "completed",
  max_cost: 100_000_000,
  cost: 2_682_130,
  question_count: 200,
  counts: COUNTS,
  scored: { question_count: 160, invented: 9 },
  median_first_text_ms: 1_200,
  created_by: "u1",
  created_at: "2026-12-22T09:00:00Z",
  started_at: "2026-12-22T09:00:01Z",
  finished_at: "2026-12-22T09:01:00Z",
  ...changes,
});

export const evalAnswer = (changes: Partial<EvalAnswer> = {}): EvalAnswer => ({
  question_id: "math-1",
  task_type: "math",
  scoring: "number",
  prompt: "12 çarpı 12 kaç eder?",
  expected: ["144"],
  status: "answered",
  answer: "144 eder.",
  outcome: "correct",
  error_code: null,
  first_text_ms: 900,
  total_ms: 1_500,
  input_tokens: 500,
  output_tokens: 20,
  reasoning_tokens: 0,
  cost: 10_000,
  ...changes,
});
