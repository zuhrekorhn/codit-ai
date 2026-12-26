// Testlerin kullandığı örnek harcama özeti ve istek kaydı.
import type {
  ModelUsage,
  UsageDay,
  UsageRequest,
  UsageSummary,
  UsageTotals,
} from "@codit/api-client";

export function usageTotals(changes: Partial<UsageTotals> = {}): UsageTotals {
  return {
    request_count: 0,
    failed_count: 0,
    admin_count: 0,
    media_count: 0,
    input_tokens: 0,
    output_tokens: 0,
    total_cost: 0,
    platform_cost: 0,
    estimated_cost: 0,
    admin_cost: 0,
    unknown_cost_count: 0,
    web_search_calls: 0,
    web_search_cost: 0,
    cacheable_input_tokens: 0,
    cached_input_tokens: 0,
    cache_write_tokens: 0,
    cache_saving: 0,
    ...changes,
  };
}

export function usageRequest(changes: Partial<UsageRequest> = {}): UsageRequest {
  return {
    id: "r1",
    occurred_at: "2026-12-18T12:20:00Z",
    source: "chat",
    origin: "member",
    status: "completed",
    error_code: null,
    finish_reason: "stop",
    model_id: "m1",
    requested_model_id: null,
    fallback_from_model_id: null,
    fallback_from_cost: 0,
    selection_mode: "auto",
    reasoning_effort: null,
    latency_ms: 2_400,
    input_tokens: 100,
    cached_input_tokens: null,
    cache_write_tokens: null,
    output_tokens: 20,
    reasoning_tokens: null,
    usage_estimated: false,
    cost: 1_230_000,
    platform_cost: 0,
    estimated_cost: 0,
    web_search_calls: 0,
    web_search_cost: 0,
    cost_notes: [],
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
