// Üye olmadan yazan ziyaretçinin çerezleri (ADR 0014). Misafir token'ını tarayıcıdaki kod görmez.
import type { Config } from "@codit/bff/config";
import type { LoginOptions } from "@codit/bff/keycloak";
import { sealedCookie } from "@codit/bff/session";
import type { CookieJar } from "iron-session";

// account'un verdiği misafir token'ı da bu kadar geçerli.
const SEVEN_DAYS = 7 * 24 * 60 * 60;
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

export type Trial = {
  token: string;
  // Misafir ikinci mesajını yazıp girişe gittiyse o mesajın kimliği. Doluysa girişi yapan, sohbeti
  // yazan kişidir. Boşsa girişten sonra sohbetin onun olup olmadığı sorulur.
  draftId?: string | undefined;
};

// Ücretsiz hak bu rastgele kimlikle sayılır. Sohbet temizlenince silinmez, yoksa hak yenilenirdi.
export type Device = { id: string };

export function createTrial(config: Config) {
  const getTrial = sealedCookie<Trial>(config, "codit_trial", SEVEN_DAYS);
  const getDevice = sealedCookie<Device>(config, "codit_device", SEVEN_DAYS);

  // Girişten dönünce çalışır. Giriş misafirin yarım kalan mesajıyla başladıysa misafir token'ını
  // döner ki account oturumu bu kişiye bağlasın.
  async function continueAfterLogin(cookies: CookieJar, draftId: string | undefined) {
    const trial = await getTrial(cookies);
    if (!trial.token) return undefined;
    trial.draftId = draftId;
    await trial.save();
    return draftId ? trial.token : undefined;
  }

  return { getTrial, getDevice, continueAfterLogin };
}

// "Üye ol" düğmesi /auth/login?yeni=1, yarım kalan mesajla açılan giriş ?taslak=<kimlik> taşır.
export function loginOptions(request: Request): LoginOptions {
  const query = new URL(request.url).searchParams;
  const draftId = query.get("taslak") ?? "";
  return {
    isNewUser: query.get("yeni") === "1",
    ...(UUID.test(draftId) && { draftId }),
  };
}

// Üye olmadan yazma kapalıysa null. Aynı ayarı account da okur, o kapalıyken oturum açmaz.
export function guestChat() {
  const siteKey = process.env.TURNSTILE_SITE_KEY;
  return process.env.GUEST_CHAT_ENABLED === "true" && siteKey ? { siteKey } : null;
}
