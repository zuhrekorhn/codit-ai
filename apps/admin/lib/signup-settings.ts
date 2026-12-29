// Üyeliğin kime açık olduğunu okur ve değiştirir. Tarayıcıda çalışır.
import type { SignupSettings } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { failureOf, TIMEOUT_MS } from "./failure";

// Servisin kabul ettiği en fazla alan adı (account.yaml).
const MAX_DOMAINS = 20;

const FAILED = {
  401: "Oturumun bitmiş, ayar değişmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  422: "Servis alan adlarından birini kabul etmedi. Yazımlarını kontrol et.",
  unknown: "Servis bu değerleri kabul etmedi.",
};
const UNKNOWN =
  "Sonuç alınamadı, ayar değişmiş olabilir. Tekrar dene ya da kapatıp sayfadaki değere bak.";

// Okunamazsa null.
export async function readSignupSettings(): Promise<SignupSettings | null> {
  try {
    const { data } = await browserClient().GET("/v1/admin/account/signup-settings", {
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return data ?? null;
  } catch {
    return null;
  }
}

// Kutuya yazılan alan adları. Satır, boşluk ve virgülle ayrılır, baştaki @ atılır.
export function typedDomains(text: string): string[] {
  const names = text.split(/[\s,;]+/).map((name) => name.replace(/^@/, "").toLowerCase());
  return [...new Set(names.filter(Boolean))];
}

export function readSignupForm(
  form: FormData,
): { request: SignupSettings } | { errors: FieldErrors } {
  const open_to = form.get("open_to") === "domains" ? "domains" : "everyone";
  const domains = typedDomains(String(form.get("domains") ?? ""));
  const wrong = domains.find((name) => name.includes("@") || !/^[^.]+(\.[^.]+)+$/.test(name));
  if (wrong) return { errors: { domains: `"${wrong}" bir alan adı değil. Örnek: codit.com` } };
  if (domains.length > MAX_DOMAINS) {
    return { errors: { domains: `En fazla ${MAX_DOMAINS} alan adı yazabilirsin.` } };
  }
  if (open_to === "domains" && domains.length === 0) {
    return { errors: { domains: "En az bir alan adı yaz." } };
  }
  return { request: { open_to, domains } };
}

// Yöneticinin kendi alan adı listede yoksa yazılacak uyarı. Adresi okunamadıysa null.
export function ownDomainWarning(domains: string[], ownDomain: string | null) {
  if (ownDomain === null || domains.includes(ownDomain)) return null;
  return `Senin alan adın (${ownDomain}) listede yok. Sen girmeye devam edersin, ama aynı alan adını kullanan yeni kişiler üye olamaz.`;
}

export async function saveSignupSettings(settings: SignupSettings): Promise<Outcome> {
  try {
    const { response } = await browserClient().PUT("/v1/admin/account/signup-settings", {
      body: settings,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) {
      return {
        done:
          settings.open_to === "domains"
            ? "Bundan sonra yalnızca listedeki alan adlarından üye olunabilir."
            : "Üyelik herkese açıldı.",
      };
    }
    if (response.status >= 500) return { unknown: UNKNOWN };
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
