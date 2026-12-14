// Testlerin kullandığı örnek model.
import type { AdminModel, Price, RoutingRule } from "@codit/api-client";

const TIME = "2026-12-14T10:00:00Z";

// 1 milyon token için giriş 3 $, çıkış 15 $.
export const TOKEN_PRICE = {
  input_per_mtok: 300_000_000,
  output_per_mtok: 1_500_000_000,
  cache_read_per_mtok: null,
  cache_write_per_mtok: null,
  unit: null,
  unit_price: null,
};

export function price(changes: Partial<Price> = {}): Price {
  return {
    ...TOKEN_PRICE,
    id: "p1",
    model_id: "5e1d0000-0000-4000-8000-000000000001",
    valid_from: TIME,
    state: "current",
    created_by: "u1",
    created_at: TIME,
    ...changes,
  } as Price;
}

export function model(changes: Partial<AdminModel> = {}): AdminModel {
  return {
    id: "5e1d0000-0000-4000-8000-000000000001",
    code: "fake-chat",
    display_name: "Sahte model",
    provider: "openai",
    gateway: "litellm",
    gateway_model_name: "fake-chat",
    kind: "text",
    capabilities: [],
    context_window: 128_000,
    max_output_tokens: 4_096,
    status: "active",
    current_price: price(),
    used_in_rules: [],
    created_at: TIME,
    updated_at: TIME,
    activated_at: TIME,
    deactivated_at: null,
    ...changes,
  };
}

export function rule(changes: Partial<RoutingRule> = {}): RoutingRule {
  return {
    task_type: "default",
    primary_model_id: "5e1d0000-0000-4000-8000-000000000001",
    fallback_model_id: null,
    updated_by: "u1",
    updated_at: TIME,
    ...changes,
  };
}
