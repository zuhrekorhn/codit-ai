// Next bunu her sayfadan önce çalıştırır. Erişim token'ı 5 dakika yaşar, bitmek üzereyse
// burada yenilenir ve sayfa aynı istekte yeni token'ı görür (ADR 0012).
// Her sayfanın cevabına Content-Security-Policy başlığını da burası ekler. /api cevaplarına eklemez,
// çünkü görsel dosyası kendi daha sıkı kuralıyla gelir (sandbox) ve bu kural onu ezerdi.
// Burası yetki kontrolü değildir. Her sayfa oturuma kendisi bakar, servisler de token'ı doğrular.
import { nextProxyCookies } from "iron-session";
import { type NextRequest, NextResponse } from "next/server";

import type { Config } from "./config";
import { contentSecurityPolicy, type PolicyExtras } from "./content-security-policy";
import { type createKeycloak, isLoginOver } from "./keycloak";
import { logError } from "./log";
import { type createSessions, isExpiring } from "./session";

type Deps = { config: Config } & Pick<ReturnType<typeof createSessions>, "getSession"> &
  Pick<ReturnType<typeof createKeycloak>, "refreshLogin"> &
  PolicyExtras;

export function createProxy({ config, getSession, refreshLogin, frames, images }: Deps) {
  async function withFreshToken(request: NextRequest) {
    const response = NextResponse.next();
    const session = await getSession(nextProxyCookies(request, response));
    if (!session.refreshToken || !session.expiresAt) return withRequest(request, response);
    if (!isExpiring(session)) return withRequest(request, response);

    try {
      Object.assign(session, await refreshLogin(session.refreshToken));
      await session.save();
    } catch (error) {
      // Oturum yalnızca Keycloak bittiğini söylerse silinir. Keycloak'a ulaşılamıyorsa
      // kullanıcı girişini kaybetmez, sonraki sayfada yeniden denenir.
      if (isLoginOver(error)) session.destroy();
      else logError("token_refresh_failed", error);
    }
    return withRequest(request, response);
  }

  return async function proxy(request: NextRequest) {
    const policy = contentSecurityPolicy(config, { frames, images });
    // Next nonce'u isteğin başlığından okur, tarayıcı da kuralı cevabınkinden.
    request.headers.set("content-security-policy", policy);
    const response = await withFreshToken(request);
    if (!request.nextUrl.pathname.startsWith("/api/")) {
      response.headers.set("content-security-policy", policy);
    }
    return response;
  };
}

// Başlıkları değişen isteği, sayfaya ya da /api adresine yeni haliyle iletir. Next cevaba yazılan
// çerezi yalnızca sayfalara gösteriyor, /api adresleri isteğin kendi başlığını okuyor.
function withRequest(request: NextRequest, response: NextResponse) {
  const next = NextResponse.next({ request: { headers: request.headers } });
  for (const cookie of response.cookies.getAll()) next.cookies.set(cookie);
  return next;
}
