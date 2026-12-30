// Üyeyi engeller ya da engelini kaldırır. Tarayıcıda çalışır.
import type { AdminUserBlock } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { failureOf, TIMEOUT_MS } from "./failure";

export const BLOCK_REASONS = {
  abuse: "Kötüye kullanım",
  security: "Güvenlik, örneğin hesabı çalındı",
  other: "Başka bir neden",
} as const;
export type BlockReason = keyof typeof BLOCK_REASONS;

const FAILED = {
  401: "Oturumun bitmiş, işlem yapılmadı. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Bu kullanıcı bulunamadı.",
  unknown: "Servis bu işlemi kabul etmedi.",
};
// 409 cevabının kodları.
const CONFLICTS: Record<string, string> = {
  account_deleted: "Bu kullanıcı az önce hesabını silmiş.",
  user_is_admin: "Bu kişi yönetici. Engellemek için önce yönetici yetkisinin kaldırılması gerekir.",
  cannot_block_self: "Kendi hesabını engelleyemezsin.",
};
const UNKNOWN =
  "Sonuç alınamadı, işlem yapılmış olabilir. Tekrar denemen bir şey bozmaz. Kapatırsan üyenin durumuna bak.";
// Keycloak cevap vermedi, account-worker dakikada bir yeniden dener.
export const PENDING = "Giriş sistemi şu an cevap vermiyor, birkaç dakika içinde uygulanacak.";

export function readReason(form: FormData): { request: BlockReason } | { errors: FieldErrors } {
  const reason = form.get("reason");
  return typeof reason === "string" && reason in BLOCK_REASONS
    ? { request: reason as BlockReason }
    : { errors: { reason: "Bir neden seç." } };
}

export const blockUser = (userId: string, reason: BlockReason) =>
  outcomeOf(
    "Üye engellendi.",
    browserClient().PUT("/v1/admin/users/{user_id}/block", {
      params: { path: { user_id: userId } },
      body: { reason },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );

export const unblockUser = (userId: string) =>
  outcomeOf(
    "Üyenin engeli kaldırıldı.",
    browserClient().DELETE("/v1/admin/users/{user_id}/block", {
      params: { path: { user_id: userId } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }),
  );

type Answer = Promise<{ data?: AdminUserBlock; error?: { code: string }; response: Response }>;

async function outcomeOf(done: string, request: Answer): Promise<Outcome> {
  try {
    const { data, error, response } = await request;
    if (data) return { done: data.is_applied ? done : `${done} ${PENDING}` };
    if (response.status >= 500) return { unknown: UNKNOWN };
    const conflict = error && CONFLICTS[error.code];
    if (conflict) return { failure: { text: conflict, signedOut: false } };
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
