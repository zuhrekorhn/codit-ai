// Testlerin kullandığı örnek sınırlar.
import type { SpendingLimits } from "@codit/api-client";

export const spendingLimits = (changes: Partial<SpendingLimits> = {}): SpendingLimits => ({
  day: "2026-12-20",
  resets_at: "2026-12-20T21:00:00Z",
  total: { limit_cost: 500_000_000, spent_cost: 200_000_000, reserved_cost: 50_000_000 },
  free: { limit_cost: 200_000_000, spent_cost: 20_000_000, reserved_cost: 0 },
  free_guest_spent_cost: 5_000_000,
  max_open_answers: 3,
  workspace_share_percent: 100,
  free_workspace_limit_cost: 10_000_000,
  updated_at: "2026-12-19T09:30:00.123456Z",
  ...changes,
});
