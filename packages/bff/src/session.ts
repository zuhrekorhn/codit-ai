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
};

const TEN_MINUTES = 10 * 60;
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
  function options(name: string, ttl: number): SessionOptions {
    const secure = config.appUrl().startsWith("https:");
    return {
      // __Host- öneki: tarayıcı çerezi yalnızca HTTPS'te ve yalnızca bu adrese bağlı kabul eder.
      cookieName: secure ? `__Host-${name}` : name,
      password: config.sessionSecret(),
      ttl,
      cookieOptions: { httpOnly: true, sameSite: "lax", secure, path: "/" },
    };
  }

  return {
    getSession: (cookies: CookieStore | CookieJar) =>
      getIronSession<Session>(cookies, options(sessionCookie, sessionSeconds)),
    getLoginAttempt: (cookies: CookieStore | CookieJar) =>
      getIronSession<LoginAttempt>(cookies, options(loginCookie, TEN_MINUTES)),
  };
}
