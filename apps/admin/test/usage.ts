// Testlerin kullandığı örnek harcama özeti.
import type { ModelUsage, UsageDay, UsageSummary, UsageTotals } from "@codit/api-client";

export function usageTotals(changes: Partial<UsageTotals> = {}): UsageTotals {
  return {
    request_count: 0,
    failed_count: 0,
    admin_count: 0,
    input_tokens: 0,
    output_tokens: 0,
    total_cost: 0,
    platform_cost: 0,
    estimated_cost: 0,
    admin_cost: 0,
    unknown_cost_count: 0,
    ...changes,
  };
}

export const usageDay = (date: string, changes: Partial<UsageTotals> = {}): UsageDay => ({
  ...usageTotals(changes),
  date,
});

export const modelUsage = (
  model_id: string | null,
  changes: Partial<UsageTotals> = {},
): ModelUsage => ({ ...usageTotals(changes), model_id });

export function usageSummary(
  totals: Partial<UsageTotals> = {},
  parts: Partial<Pick<UsageSummary, "days" | "models">> = {},
): UsageSummary {
  return {
    totals: usageTotals(totals),
    days: [],
    models: [],
    last_record_at: "2026-12-18T12:20:00Z",
    ...parts,
  };
}
