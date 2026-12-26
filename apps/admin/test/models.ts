// Testlerin kullandığı örnek model.
import type {
  KnownModel,
  AdminModel,
  AuditLog,
  Price,
  RoutingRule,
  SystemPrompt,
} from "@codit/api-client";

const TIME = "2026-12-14T10:00:00Z";

// 1 milyon token için giriş 3 $, çıkış 15 $.
export const TOKEN_PRICE = {
  input_per_mtok: 300_000_000,
  output_per_mtok: 1_500_000_000,
  cache_read_per_mtok: null,
  cache_write_per_mtok: null,
  web_search_per_call: null,
  unit: null,
  unit_price: null,
};

// Giriş 272.000 token'ı geçince giriş 6 $, çıkış 22,50 $.
export const LONG_PRICE = {
  long_above_tokens: 272_000,
  long_input_per_mtok: 600_000_000,
  long_output_per_mtok: 2_250_000_000,
  long_cache_read_per_mtok: 60_000_000,
  long_cache_write_per_mtok: null,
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
    provider: "fake",
    gateway: "litellm",
    gateway_model_name: "fake-chat",
    kind: "text",
    capabilities: [],
    context_window: 128_000,
    max_output_tokens: 4_096,
    reasoning_effort: null,
    thinking: null,
    status: "active",
    current_price: price(),
    used_in_rules: [],
    image_options: [],
    created_at: TIME,
    updated_at: TIME,
    activated_at: TIME,
    deactivated_at: null,
    closed_with_provider: false,
    ...changes,
  };
}

// Sahte görsel sağlayıcısının ölçülmüş tablosu (seed.py ile aynı).
export const IMAGE_OPTIONS: AdminModel["image_options"] = [
  ["square", "low", 1024, 1024, 272],
  ["square", "medium", 1024, 1024, 1056],
  ["landscape", "low", 1536, 1024, 400],
  ["landscape", "medium", 1536, 1024, 1568],
  ["portrait", "low", 1024, 1536, 408],
  ["portrait", "medium", 1024, 1536, 1584],
].map(([aspect, quality, width, height, tokens]) => ({
  aspect: aspect as "square",
  quality: quality as "low",
  width: width as number,
  height: height as number,
  expected_output_tokens: tokens as number,
  measured: true,
}));

// OpenAI'ın görsel modeli gibi token fiyatlı görsel modeli: giriş 5 $, çıkış 30 $.
export function imageModel(changes: Partial<AdminModel> = {}): AdminModel {
  return model({
    id: "5e1d0000-0000-4000-8000-000000000011",
    code: "fake-image",
    display_name: "Sahte görsel",
    gateway_model_name: "fake-image",
    kind: "image",
    context_window: null,
    max_output_tokens: null,
    current_price: price({ input_per_mtok: 500_000_000, output_per_mtok: 3_000_000_000 }),
    ...changes,
  });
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

export function auditLog(changes: Partial<AuditLog> = {}): AuditLog {
  return {
    id: "l1",
    occurred_at: TIME,
    actor_type: "user",
    actor_user_id: "u1",
    actor_roles: ["admin"],
    action: "model.activated",
    target_type: "model",
    target_id: "m1",
    before: { status: "test" },
    after: { status: "active" },
    trace_id: "t1",
    ...changes,
  };
}

export function systemPrompt(changes: Partial<SystemPrompt> = {}): SystemPrompt {
  return {
    version: "v1",
    text: "Kısa ve doğru cevap ver.",
    search_text: null,
    image_text: null,
    note: "İlk sürüm",
    eval_note: null,
    tokens: 23,
    search_tokens: null,
    image_tokens: null,
    is_live: false,
    was_live: false,
    created_by: null,
    created_at: "2026-12-22T09:00:00Z",
    last_published_at: null,
    ...changes,
  };
}

export const knownModel = (changes: Partial<KnownModel> = {}): KnownModel => ({
  provider: "anthropic",
  gateway_model_name: "anthropic/claude-opus-5-6",
  kind: "text",
  is_available: true,
  is_supported: true,
  capabilities: ["vision", "tools"],
  reasoning_efforts: ["none", "low", "medium"],
  max_input_tokens: 1_000_000,
  max_output_tokens: 128_000,
  price: {
    input_per_mtok: 400_000_000,
    output_per_mtok: 2_000_000_000,
    cache_read_per_mtok: 20_000_000,
    cache_write_per_mtok: 500_000_000,
    unit: null,
    unit_price: null,
  } as KnownModel["price"],
  price_changes_at: null,
  has_off_peak_price: false,
  closes_at: null,
  successor: null,
  catalog_model_id: null,
  ...changes,
});
