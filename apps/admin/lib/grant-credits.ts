// Üyeye elle kredi verir. Tarayıcıda çalışır.
import { type CreditsPerUsd, millicreditsOf } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { RATE_CHANGED } from "./credit-rate";
import { creditText } from "./credit-text";
import { istanbulDay } from "./date-range";
import { failureOf, TIMEOUT_MS } from "./failure";

// Servis tek seferde 10 dolarlıktan fazlasını kabul etmez (billing.yaml).
const MAX_USD = 10;
export const maxCredits = (rate: number, maxUsd = MAX_USD) => maxUsd * rate;
export const NOTE_MAX_LENGTH = 500;

const FAILED = {
  401: "Oturumun bitmiş, kredi verilmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  409: "Bu üyenin hesabı kapatılmış, kredi verilemez.",
  unknown: "Servis bu değerleri kabul etmedi.",
};
const UNKNOWN =
  "Sonuç alınamadı, kredi verilmiş olabilir. Tekrar denersen aynı kredi ikinci kez verilmez. Kapatırsan yeniden vermeden önce kredi hareketlerine bak.";

export type Grant = {
  amount_millicredits: number;
  credits_per_usd: CreditsPerUsd;
  note: string;
  expires_at: string | null;
};

// "1.000" Türkçede bindir. Noktanın yanlış yerde durduğu sayı kabul edilmez.
export function wholeCredits(text: string, rate: number, maxUsd?: number): number | null {
  const typed = text.trim();
  if (!/^(\d+|\d{1,3}(\.\d{3})+)$/.test(typed)) return null;
  const credits = Number(typed.replaceAll(".", ""));
  return credits >= 1 && credits <= maxCredits(rate, maxUsd) ? credits : null;
}

export const rangeText = (rate: number, maxUsd?: number) =>
  `1 ile ${maxCredits(rate, maxUsd).toLocaleString("tr")} arasında bir tam sayı`;

export function costText(credits: number, rate: number) {
  const digits = { minimumFractionDigits: 2, maximumFractionDigits: 4 };
  const usd = (credits / rate).toLocaleString("tr", digits);
  return `Bize en fazla ${usd} $ harcatır.`;
}

export function readNote(form: FormData): { note: string } | { error: string } {
  const note = String(form.get("note") ?? "").trim();
  return note ? { note } : { error: "Nedenini yaz." };
}

export function readGrant(
  form: FormData,
  rate: CreditsPerUsd,
): { request: Grant } | { errors: FieldErrors } {
  const errors: FieldErrors = {};
  const credits = wholeCredits(String(form.get("credits") ?? ""), rate);
  if (credits === null) errors.credits = `${rangeText(rate)} yaz.`;
  const note = readNote(form);
  if ("error" in note) errors.note = note.error;
  const day = String(form.get("last_day") ?? "");
  if (day && day < istanbulDay(new Date())) errors.last_day = "Bugün ya da sonrası bir gün seç.";
  if (credits === null || "error" in note || errors.last_day) return { errors };
  return {
    request: {
      amount_millicredits: millicreditsOf(credits, rate),
      credits_per_usd: rate,
      note: note.note,
      // Türkiye saatiyle o günün sonu.
      expires_at: day ? `${day}T23:59:59+03:00` : null,
    },
  };
}

// key: pencere açılınca bir kez üretilir. Aynı anahtarlı istek krediyi ikinci kez vermez.
export async function grantCredits(
  workspaceId: string,
  key: string,
  grant: Grant,
): Promise<Outcome> {
  try {
    const { error, response } = await browserClient().POST(
      "/v1/admin/workspaces/{workspace_id}/credit-grants",
      {
        params: { path: { workspace_id: workspaceId }, header: { "Idempotency-Key": key } },
        body: grant,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (response.ok)
      return { done: `${creditText(grant.amount_millicredits, grant.credits_per_usd)} verildi.` };
    const isReused = error?.code === "idempotency_key_reused";
    if (isReused || response.status >= 500) return { unknown: UNKNOWN };
    if (error?.code === "credit_rate_changed") {
      return { failure: { text: RATE_CHANGED, signedOut: false } };
    }
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
