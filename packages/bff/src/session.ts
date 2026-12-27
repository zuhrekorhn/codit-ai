// Oturum, tarayıcıda şifreli bir çerezde durur (ADR 0012). İçini yalnızca bu sunucu açabilir.
import {
  type CookieJar,
  type CookieStore,
  getIronSession,
  type SessionOptions,
} from "iron-session";

import type { Config } from "./config";

export type Session = {
  accessToken: string;
  refreshToken: string;
  // Erişim token'ının biteceği an (Date.now() gibi milisaniye).
  expiresAt: number;
};

// Giriş başlarken üretilir, kullanıcı Keycloak'tan dönünce karşılaştırılıp silinir.
export type LoginAttempt = {
  state: string;
  nonce: string;
  codeVerifier: string;
  // Girişin başladığı an (milisaniye). Parolanın bundan sonra girildiğine bakmak için.
  startedAt: number;
  // Parolası yeniden sorulan kullanıcının döneceği sayfa.
  returnTo?: string | undefined;
  // Giriş bir misafirin yarım kalan mesajıyla başladıysa o mesajın tarayıcıdaki kimliği.
  draftId?: string | undefined;
  // Bu giriş, süresi dolan bir girişin yerine kendiliğinden başladı. İkinci kez başlamaz.
  isRetry?: boolean;
};

// En uzun yaşayan e-posta bağlantısıyla, yani doğrulama bağlantısıyla aynı. Üye olan kişi
// bağlantıyı ertesi sabah açabilir. Çerez daha önce bitseydi girişi hatayla biterdi.
const LOGIN_SECONDS = 24 * 60 * 60;
const REFRESH_BEFORE_MS = 60_000;

// Erişim token'ı bitmiş ya da bitmek üzere mi?
export function isExpiring({ expiresAt = 0 }: Partial<Session>) {
  return expiresAt - Date.now() <= REFRESH_BEFORE_MS;
}

// Tarayıcı yerelde çerezleri porta göre ayırmıyor. İki uygulama aynı adı kullansaydı biri
// diğerinin oturumunu bozardı, bu yüzden adları uygulama verir.
type Cookies = { sessionCookie: string; loginCookie: string; sessionSeconds: number };

export function createSessions(
  config: Config,
  { sessionCookie, loginCookie, sessionSeconds }: Cookies,
) {
  return {
    getSession: sealedCookie<Session>(config, sessionCookie, sessionSeconds),
    getLoginAttempt: sealedCookie<LoginAttempt>(config, loginCookie, LOGIN_SECONDS),
  };
}

// İçini yalnızca bu sunucunun okuyabildiği, JavaScript'in göremediği çerez.
export function sealedCookie<T extends object>(config: Config, name: string, ttl: number) {
  function options(): SessionOptions {
    const secure = config.appUrl().startsWith("https:");
    return {
      // __Host- öneki: tarayıcı çerezi yalnızca HTTPS'te ve yalnızca bu adrese bağlı kabul eder.
      cookieName: secure ? `__Host-${name}` : name,
      password: config.sessionSecret(),
      ttl,
      cookieOptions: { httpOnly: true, sameSite: "lax", secure, path: "/" },
    };
  }
  return (cookies: CookieStore | CookieJar) => getIronSession<T>(cookies, options());
}
