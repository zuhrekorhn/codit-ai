// Testlerin kullandığı örnek harcama özeti.
import type { UsageSummary, UsageTotals } from "@codit/api-client";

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

export function usageSummary(totals: Partial<UsageTotals> = {}): UsageSummary {
  return {
    totals: usageTotals(totals),
    days: [],
    models: [],
    last_record_at: "2026-12-18T12:20:00Z",
  };
}
