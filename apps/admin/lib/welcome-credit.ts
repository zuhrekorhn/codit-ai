// Hoş geldin kredisinin ayarını okur ve değiştirir. Tarayıcıda çalışır.
import { millicreditsOf, type WelcomeCredit } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { RATE_CHANGED } from "./credit-rate";
import { creditNumber, creditText } from "./credit-text";
import { failureOf, TIMEOUT_MS } from "./failure";
import { rangeText, wholeCredits } from "./grant-credits";

// 1 milikredi kaç mikro-cent (billing.yaml).
const MILLICREDIT_COST = 100;

export const CLOSED =
  "Kredi kapalıyken yeni üye, sen Kullanıcılar sayfasından kredi vermeden mesaj yazamaz. Paketler henüz satışta değil.";

const FAILED = {
  409: RATE_CHANGED,
  401: "Oturumun bitmiş, ayar değişmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: "Servis bu değerleri kabul etmedi.",
};
const UNKNOWN =
  "Sonuç alınamadı, ayar değişmiş olabilir. Tekrar dene ya da kapatıp sayfadaki değere bak.";

// Okunamazsa null.
export async function readWelcomeCredit(): Promise<WelcomeCredit | null> {
  try {
    const { data } = await browserClient().GET("/v1/admin/billing/welcome-credit", {
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return data ?? null;
  } catch {
    return null;
  }
}

// Kutuda ilk görünen miktar. Yeni oranda küsurlu olabilir.
export const amountText = ({ amount_millicredits: amount, credits_per_usd: rate }: WelcomeCredit) =>
  creditNumber(amount, rate);

// Kutudaki miktarın milikredisi. Miktara dokunulmadıysa eldeki değer olduğu gibi kalır.
export function typedAmount(text: string, current: WelcomeCredit): number | null {
  if (text === amountText(current)) return current.amount_millicredits;
  const credits = wholeCredits(text, current.credits_per_usd);
  return credits === null ? null : millicreditsOf(credits, current.credits_per_usd);
}

export function readSetting(
  form: FormData,
  current: WelcomeCredit,
): { request: WelcomeCredit } | { errors: FieldErrors } {
  const { credits_per_usd } = current;
  const amount = typedAmount(String(form.get("credits") ?? ""), current);
  if (amount === null) return { errors: { credits: `${rangeText(credits_per_usd)} yaz.` } };
  return {
    request: {
      is_enabled: form.get("is_enabled") !== null,
      amount_millicredits: amount,
      credits_per_usd,
    },
  };
}

// dailyLimit: bir üyenin bu krediyle günlük sınırı (USD mikro-cent). Okunamadıysa null.
export function usageText(setting: WelcomeCredit, dailyLimit: number | null) {
  const { amount_millicredits: millicredits, credits_per_usd: rate } = setting;
  if (dailyLimit === null) return null;
  if (dailyLimit === 0) return "Bir üyenin günlük sınırı 0 olduğu için bu kredi kullanılamıyor.";
  const days = Math.ceil((millicredits * MILLICREDIT_COST) / dailyLimit);
  if (days <= 1) return "Üye bu kredinin hepsini bir günde harcayabilir.";
  const perDay = creditText(Math.floor(dailyLimit / MILLICREDIT_COST), rate);
  return `Günlük sınır yüzünden üye günde en fazla ${perDay} harcayabilir. Kredinin bitmesi en az ${days} gün sürer.`;
}

export async function saveWelcomeCredit(setting: WelcomeCredit): Promise<Outcome> {
  try {
    const { response } = await browserClient().PUT("/v1/admin/billing/welcome-credit", {
      body: setting,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) {
      const amount = creditText(setting.amount_millicredits, setting.credits_per_usd);
      return {
        done: setting.is_enabled
          ? `Bundan sonra gelen her yeni üyeye ${amount} verilecek.`
          : "Hoş geldin kredisi kapandı. Daha önce verilen krediler duruyor.",
      };
    }
    if (response.status >= 500) return { unknown: UNKNOWN };
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
