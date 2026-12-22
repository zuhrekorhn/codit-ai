// Bilinen modelin fiyatını ikinci bir kaynakla karşılaştırır. Tarayıcıda çalışır.
import type { PriceAmounts } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { NewModelKind } from "./model-form";
import type { PriceFieldName } from "./price-form";

const TIMEOUT_MS = 15_000;

const FIELDS: PriceFieldName[] = [
  "input_per_mtok",
  "output_per_mtok",
  "cache_read_per_mtok",
  "cache_write_per_mtok",
  "web_search_per_call",
  "long_above_tokens",
  "long_input_per_mtok",
  "long_output_per_mtok",
  "long_cache_read_per_mtok",
  "long_cache_write_per_mtok",
];

// price null ise model orada yok ya da fiyatı okunamıyor. failed: kaynağa ulaşılamadı.
export type SecondPrice = { status: "ready"; price: PriceAmounts | null } | { status: "failed" };

export async function readSecondPrice(name: string, kind: NewModelKind): Promise<SecondPrice> {
  try {
    const { data } = await browserClient().GET("/v1/admin/known-models/second-price", {
      params: { query: { gateway_model_name: name, kind } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return data
      ? { status: "ready", price: data.price as PriceAmounts | null }
      : { status: "failed" };
  } catch {
    return { status: "failed" };
  }
}

// Tutarı farklı olan alanlar. Boş bırakılan ücret, yazılmamış ücretle aynıdır.
export const differentFields = (one: PriceAmounts, other: PriceAmounts) =>
  FIELDS.filter((name) => (one[name] ?? null) !== (other[name] ?? null));
