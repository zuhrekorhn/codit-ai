// Oturum, tarayıcıda şifreli bir çerezde durur (ADR 0012). İçini yalnızca bu sunucu açabilir.
import {
  type CookieJar,
  type CookieStore,
  getIronSession,
  type SessionOptions,
} from "iron-session";

import { config } from "./config";

export type Session = {
  accessToken: string;
  refreshToken: string;
  // Erişim token'ının biteceği an (Date.now() gibi milisaniye).
  expiresAt: number;
};

// Giriş başlarken üretilir, kullanıcı Keycloak'tan dönünce karşılaştırılıp silinir.
type LoginAttempt = {
  state: string;
  nonce: string;
  codeVerifier: string;
  // Parolası yeniden sorulan kullanıcının döneceği sayfa.
  returnTo?: string | undefined;
};

const SEVEN_DAYS = 7 * 24 * 60 * 60; // Keycloak'taki ssoSessionIdleTimeout ile aynı
const TEN_MINUTES = 10 * 60;

function options(name: string, ttl: number): SessionOptions {
  const secure = config.webUrl().startsWith("https:");
  return {
    // __Host- öneki: tarayıcı çerezi yalnızca HTTPS'te ve yalnızca bu adrese bağlı kabul eder.
    cookieName: secure ? `__Host-${name}` : name,
    password: config.sessionSecret(),
    ttl,
    cookieOptions: { httpOnly: true, sameSite: "lax", secure, path: "/" },
  };
}

const REFRESH_BEFORE_MS = 60_000;

// Erişim token'ı bitmiş ya da bitmek üzere mi?
export function isExpiring({ expiresAt = 0 }: Partial<Session>) {
  return expiresAt - Date.now() <= REFRESH_BEFORE_MS;
}

export function getSession(cookies: CookieStore | CookieJar) {
  return getIronSession<Session>(cookies, options("codit_session", SEVEN_DAYS));
}

export function getLoginAttempt(cookies: CookieStore | CookieJar) {
  return getIronSession<LoginAttempt>(cookies, options("codit_login", TEN_MINUTES));
}
