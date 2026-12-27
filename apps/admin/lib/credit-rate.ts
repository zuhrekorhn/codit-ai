// 1 doların ekranda kaç kredi olarak göründüğü: okunması ve değiştirilmesi.
import type { CreditsPerUsd } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";
import { logError } from "@codit/bff/log";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import type { gatewayClient } from "./bff";
import { failureOf, TIMEOUT_MS } from "./failure";

// Servisin kabul ettiği oranlar (billing.yaml).
export const RATES: CreditsPerUsd[] = [100, 200, 500, 1000, 2000, 5000, 10_000];

// Kredi yazılırken oran değiştiyse servis isteği reddeder.
export const RATE_CHANGED =
  "Kredi oranı bu sırada değişti, hiçbir şey kaydedilmedi. Pencereyi kapatıp yeniden aç.";

const FAILED = {
  401: "Oturumun bitmiş, oran değişmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: "Servis bu oranı kabul etmedi.",
};
const UNKNOWN =
  "Sonuç alınamadı, oran değişmiş olabilir. Tekrar dene ya da kapatıp sayfadaki değere bak.";

export const rateText = (rate: number) => `1 $ = ${rate.toLocaleString("tr")} kredi`;

// Sunucuda çalışır. Okunamazsa null, yerine başka bir oran varsayılmaz.
export async function loadCreditRate(client: ReturnType<typeof gatewayClient>) {
  try {
    const { data, response } = await client.GET("/v1/admin/billing/credit-rate");
    if (!data) throw new Error(`credit rate: ${response.status}`);
    return data.credits_per_usd;
  } catch (error) {
    logError("credit_rate_load_failed", error);
    return null;
  }
}

export function readRate(form: FormData): { request: CreditsPerUsd } | { errors: FieldErrors } {
  const rate = RATES.find((one) => String(one) === form.get("rate"));
  return rate ? { request: rate } : { errors: { rate: "Listeden bir oran seç." } };
}

export async function saveCreditRate(rate: CreditsPerUsd): Promise<Outcome> {
  try {
    const { response } = await browserClient().PUT("/v1/admin/billing/credit-rate", {
      body: { credits_per_usd: rate },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return { done: `Oran değişti: ${rateText(rate)}.` };
    if (response.status >= 500) return { unknown: UNKNOWN };
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
