// Verilen kredinin harcanmamış kısmını geri alır. Tarayıcıda çalışır.
import type { CreditEntry } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { creditText } from "./credit-text";
import { failureOf, TIMEOUT_MS } from "./failure";
import { readNote } from "./grant-credits";

const FAILED = {
  401: "Oturumun bitmiş, kredi geri alınmadı. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Bu kredi bulunamadı.",
  unknown: "Servis bu işlemi kabul etmedi.",
};
// 409 cevabının kodları.
const CONFLICTS: Record<string, string> = {
  grant_not_revocable: "Satın alınan kredi buradan geri alınamaz.",
  nothing_to_revoke:
    "Geri alınacak kredi kalmamış. Harcanmış, süresi dolmuş ya da az önce geri alınmış olabilir. Kalanı süren bir cevaba ayrıldıysa cevap bitince yeniden dene.",
};
const UNKNOWN =
  "Sonuç alınamadı, kredi geri alınmış olabilir. Tekrar denersen aynı kredi iki kez düşmez. Kapatırsan hareketlere bak.";

// Satın alınan kredinin iadesi ödemeyle birlikte yapılacak.
export function isRevocable({ type, source, remaining_millicredits: remaining }: CreditEntry) {
  return type === "grant" && ["trial", "adjustment"].includes(source) && (remaining ?? 0) > 0;
}

export function readRevoke(form: FormData): { request: string } | { errors: FieldErrors } {
  const note = readNote(form);
  return "error" in note ? { errors: { note: note.error } } : { request: note.note };
}

export async function revokeCredits(grantId: string, note: string, rate: number): Promise<Outcome> {
  try {
    const { data, error, response } = await browserClient().POST(
      "/v1/admin/billing/credit-grants/{grant_id}/revoke",
      {
        params: { path: { grant_id: grantId } },
        body: { note },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    // Pencere açıkken kredi harcanmış olabilir, bu yüzden servisin söylediği tutar yazılır.
    if (data)
      return { done: `${creditText(Math.abs(data.amount_millicredits), rate)} geri alındı.` };
    if (response.status >= 500) return { unknown: UNKNOWN };
    const conflict = error && CONFLICTS[error.code];
    if (conflict) return { failure: { text: conflict, signedOut: false } };
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
