// Yönetici ekler, yetkisini kaldırır ya da telefonunu sıfırlar. Tarayıcıda çalışır.
import type { AdminAccount } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { failureOf, TIMEOUT_MS } from "./failure";

// E-posta en fazla bu kadar uzun olabilir, sözleşmedeki sınır da budur.
export const EMAIL_MAX_LENGTH = 254;

// Parolası silinen kişinin panele yeniden girmek için yapacakları.
export const NEXT_STEPS =
  "Panelin giriş sayfasındaki “Parolanı mı unuttun?” bağlantısıyla yeni parola koymalı, sonra girişte telefonunu tanıtmalı.";

const FAILED = {
  401: "Oturumun bitmiş, işlem yapılmadı. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: "Servis bu işlemi kabul etmedi.",
};
const NO_MEMBER =
  "Bu e-postayla siteye girmiş bir üye yok. Kişi önce siteye üye olup bir kez giriş yapmalı.";
const NO_USER = "Bu kişi bulunamadı.";
// 409 cevabının kodları.
const CONFLICTS: Record<string, string> = {
  account_deleted: "Bu kişi hesabını silmiş.",
  admin_change_in_progress: "Şu an başka bir yönetici işlemi sürüyor. Birazdan yeniden dene.",
  cannot_remove_self: "Kendi yetkini kaldıramazsın.",
  cannot_reset_self: "Kendi telefonunu sıfırlayamazsın.",
  email_not_verified: "Bu üye e-postasını doğrulamamış. Önce gelen postadaki bağlantıya tıklamalı.",
  not_an_admin: "Bu kişi artık yönetici değil.",
  user_blocked: "Bu üye engelli. Yönetici olması için önce engelinin kaldırılması gerekir.",
};
const UNKNOWN =
  "Sonuç alınamadı, işlem yapılmış ya da yarıda kalmış olabilir. Tekrar denemen bir şey bozmaz. Kapatırsan listeye bak.";

export function readEmail(form: FormData): { request: string } | { errors: FieldErrors } {
  const value = form.get("email");
  const email = typeof value === "string" ? value.trim() : "";
  const isValid = /^[^\s@]+@[^\s@]+$/.test(email) && email.length <= EMAIL_MAX_LENGTH;
  return isValid ? { request: email } : { errors: { email: "Geçerli bir e-posta yaz." } };
}

export const addAdmin = (email: string) =>
  outcomeOf(
    browserClient().POST("/v1/admin/account/admins", { body: { email }, signal: timeout() }),
    addedText,
    NO_MEMBER,
  );

export const removeAdmin = (userId: string, name: string) =>
  outcomeOf(
    browserClient().DELETE("/v1/admin/account/admins/{user_id}", {
      params: { path: { user_id: userId } },
      signal: timeout(),
    }),
    () => `${name} artık yönetici değil.`,
    NO_USER,
  );

export const resetPhone = (userId: string, name: string) =>
  outcomeOf(
    browserClient().POST("/v1/admin/account/admins/{user_id}/phone-reset", {
      params: { path: { user_id: userId } },
      signal: timeout(),
    }),
    () => `${name}: telefonu sıfırlandı. ${NEXT_STEPS}`,
    NO_USER,
  );

const timeout = () => AbortSignal.timeout(TIMEOUT_MS);

function addedText(status: number, admin?: AdminAccount) {
  const name = admin?.display_name ?? "Bu kişi";
  if (status === 201) return `${name} artık yönetici. ${NEXT_STEPS}`;
  const already = `${name} zaten yönetici, hiçbir şeyi değişmedi.`;
  return admin?.has_phone === false ? `${already} ${NEXT_STEPS}` : already;
}

type Answer<Data> = Promise<{ data?: Data; error?: { code: string }; response: Response }>;

async function outcomeOf<Data>(
  request: Answer<Data>,
  done: (status: number, data?: Data) => string,
  notFound: string,
): Promise<Outcome> {
  try {
    const { data, error, response } = await request;
    if (response.ok) return { done: done(response.status, data) };
    if (response.status >= 500) return { unknown: UNKNOWN };
    const conflict = error && CONFLICTS[error.code];
    if (conflict) return { failure: { text: conflict, signedOut: false } };
    return { failure: failureOf(response.status, { ...FAILED, 404: notFound }) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
