// Misafir ayarlarını okur ve değiştirir. Tarayıcıda çalışır.
import type { TrialSettings } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { failureOf, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, ayar değişmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: "Servis bu değerleri kabul etmedi.",
};
const UNKNOWN =
  "Sonuç alınamadı, ayar değişmiş olabilir. Tekrar dene ya da kapatıp sayfadaki değerlere bak.";

// max: servisin kabul ettiği en yüksek değer (account.yaml).
export const TRIAL_FIELDS = [
  { name: "messages_per_device", label: "Bir cihazın günlük mesajı", max: 20 },
  { name: "messages_per_ip", label: "Bir IP adresinin günlük mesajı", max: 500 },
  { name: "daily_cap", label: "Bütün misafirlerin günlük mesajı", max: 5000 },
] as const;

export const rangeOf = (max: number) => `1 ile ${max.toLocaleString("tr")} arasında bir tam sayı`;

// Okunamazsa null.
export async function readTrialSettings(): Promise<TrialSettings | null> {
  try {
    const { data } = await browserClient().GET("/v1/admin/account/trial-settings", {
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return data ?? null;
  } catch {
    return null;
  }
}

export function readTrialForm(
  form: FormData,
): { request: TrialSettings } | { errors: FieldErrors } {
  const errors: FieldErrors = {};
  const request: TrialSettings = {
    is_open: form.get("is_open") !== null,
    messages_per_device: 0,
    messages_per_ip: 0,
    daily_cap: 0,
  };
  for (const { name, max } of TRIAL_FIELDS) {
    const count = countOf(String(form.get(name) ?? ""));
    if (count === null || count < 1 || count > max) errors[name] = `${rangeOf(max)} yaz.`;
    else request[name] = count;
  }
  return Object.keys(errors).length > 0 ? { errors } : { request };
}

// "2.000" iki bindir. "1,5" ve "2.5" kabul edilmez.
function countOf(text: string): number | null {
  const typed = text.trim();
  return /^(\d+|\d{1,3}(\.\d{3})+)$/.test(typed) ? Number(typed.replaceAll(".", "")) : null;
}

export async function saveTrialSettings(settings: TrialSettings): Promise<Outcome> {
  try {
    const { response } = await browserClient().PUT("/v1/admin/account/trial-settings", {
      body: settings,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) {
      return {
        done: settings.is_open
          ? "Misafir sohbeti açık. Yeni sınırlar hemen geçerli oldu."
          : "Misafir sohbeti kapalı. Ziyaretçiler artık giriş sayfasını görür.",
      };
    }
    if (response.status >= 500) return { unknown: UNKNOWN };
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
