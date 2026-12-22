// Sınavın tahmini tutarını sorar ve sınavı başlatır. Tarayıcıda çalışır.
import type { AdminModel, EvalEstimate } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import { type Failure, failureOf, TIMEOUT_MS } from "./failure";
import { microCents } from "./price-form";
import { usdText } from "./price-text";

export type WantedEval = {
  eval_set: string;
  model_id: string;
  reasoning_effort: AdminModel["reasoning_effort"];
};
export type NewEval = WantedEval & { system_prompt_version: string; max_cost: number };

// Tahmin alınamazsa null.
export async function estimateEval(wanted: WantedEval): Promise<EvalEstimate | null> {
  try {
    const { data } = await browserClient().POST("/v1/admin/eval-runs/estimate", {
      body: wanted,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return data ?? null;
  } catch {
    return null;
  }
}

const CENT = 1_000_000;

// Önerilen sınır kuruşu kuruşuna değil, bir üst sente yuvarlanır.
export const suggestedLimit = (estimate: EvalEstimate, runLimit: number) =>
  Math.min(Math.ceil(estimate.suggested_max_cost / CENT) * CENT, runLimit);

// Yazı geçersizse hatayı döner.
export function maxCost(text: string, runLimit: number): number | string {
  const cost = microCents(text.trim());
  if (typeof cost === "string") return cost;
  if (cost === 0) return "Sıfırdan büyük bir tutar yaz.";
  return cost > runLimit ? `Bir sınav en fazla ${usdText(runLimit)} harcayabilir.` : cost;
}

const FAILED = {
  401: "Oturumun bitmiş, sınav başlamadı. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  422: "Servis bu değerleri kabul etmedi. Sayfayı yenileyip yeniden dene.",
  unknown: "Sonuç alınamadı, sınav başlamış olabilir. Yeniden denersen ikinci sınav başlamaz.",
};
const NO_BUDGET = "Bu ayın harcama sınırı yetmiyor. Üst sınırı düşür ya da süren sınavları bekle.";

// key: aynı anahtarla gelen aynı istek ikinci sınavı başlatmaz. Başarılıysa sınavın kimliğini döner.
export async function startEval(key: string, wanted: NewEval): Promise<{ id: string } | Failure> {
  try {
    const { data, error, response } = await browserClient().POST("/v1/admin/eval-runs", {
      params: { header: { "Idempotency-Key": key } },
      body: wanted,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (data) return { id: data.id };
    if (error?.code === "eval_budget_exceeded") return { text: NO_BUDGET, signedOut: false };
    return failureOf(response.status, FAILED);
  } catch {
    return { text: FAILED.unknown, signedOut: false };
  }
}
