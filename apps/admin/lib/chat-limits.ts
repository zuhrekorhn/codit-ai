// Misafirin mesaj sınırını okur ve değiştirir. Tarayıcıda çalışır.
import type { ChatLimits } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { countIn, rangeOf } from "./count-form";
import { failureOf, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, sınır değişmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: "Servis bu değeri kabul etmedi.",
};
const UNKNOWN =
  "Sonuç alınamadı, sınır değişmiş olabilir. Tekrar dene ya da kapatıp sayfadaki değere bak.";

export const GUEST_FIELD = "guest_max_characters";
// Servisin kabul ettiği aralık (chat.yaml).
const [MIN, MAX] = [500, 10_000];
export const GUEST_RANGE = rangeOf(MIN, MAX);

type GuestLimit = Pick<ChatLimits, typeof GUEST_FIELD>;

// Okunamazsa null.
export async function readChatLimits(): Promise<ChatLimits | null> {
  try {
    const { data } = await browserClient().GET("/v1/admin/chat/limits", {
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return data ?? null;
  } catch {
    return null;
  }
}

export function readGuestLimit(form: FormData): { request: GuestLimit } | { errors: FieldErrors } {
  const count = countIn(String(form.get(GUEST_FIELD) ?? ""), MIN, MAX);
  if (count === null) return { errors: { [GUEST_FIELD]: `${GUEST_RANGE} yaz.` } };
  return { request: { [GUEST_FIELD]: count } };
}

export async function saveGuestLimit(limit: GuestLimit): Promise<Outcome> {
  try {
    const { response } = await browserClient().PUT("/v1/admin/chat/limits", {
      body: limit,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return { done: "Sınır değişti. Sonraki mesajdan itibaren geçerli." };
    if (response.status >= 500) return { unknown: UNKNOWN };
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
