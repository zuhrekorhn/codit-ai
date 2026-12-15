// Giriş, Keycloak'tan dönüş ve çıkış adreslerinin yaptığı iş. Kuralları ADR 0012'de.
import { type CookieJar, webCookies } from "iron-session";

import type { Config } from "./config";
import type { createKeycloak, LoginOptions } from "./keycloak";
import { logError } from "./log";
import type { createSessions, Session } from "./session";

type Deps = { config: Config } & ReturnType<typeof createSessions> &
  Pick<ReturnType<typeof createKeycloak>, "startLogin" | "finishLogin" | "endLogin"> & {
    // Token alındıktan sonra, oturum yazılmadan önce çalışır. Profili açıp yeni token döner.
    prepareSession: (
      login: Session,
      started: { cookies: CookieJar; draftId: string | undefined },
    ) => Promise<Session>;
    // Giriş düğmesinin adresinden okunan istekler, ör. doğrudan kayıt formunu açmak.
    loginOptions?: (request: Request) => LoginOptions;
  };

export function createAuthRoutes(deps: Deps) {
  const { config, getSession, getLoginAttempt } = deps;

  // Kullanıcıyı Keycloak'ın giriş sayfasına yollar.
  async function login(request: Request) {
    const headers = new Headers({ location: `${config.appUrl()}/?giris=hata` });
    try {
      const { url, attempt } = await deps.startLogin(deps.loginOptions?.(request));
      const saved = await getLoginAttempt(webCookies(request, headers));
      Object.assign(saved, attempt);
      await saved.save();
      headers.set("location", url.href);
    } catch (error) {
      logError("login_start_failed", error);
    }
    return new Response(null, { status: 302, headers });
  }

  // Keycloak kullanıcıyı buraya geri yollar. Adresteki kod token'a çevrilip oturuma yazılır.
  async function callback(request: Request) {
    const headers = new Headers();
    const cookies = webCookies(request, headers);

    const saved = await getLoginAttempt(cookies);
    const { state, nonce, codeVerifier, startedAt, returnTo, draftId } = saved;
    saved.destroy(); // Her giriş denemesi bir kez kullanılır, başarısız olsa da.
    headers.set("location", `${config.appUrl()}${returnTo ?? "/"}?giris=hata`);

    try {
      // Bu tarayıcıda başlamamış bir giriş kabul edilmez.
      if (!state || !nonce || !codeVerifier || !startedAt)
        throw new Error("login attempt is missing");
      const query = new URL(request.url).search;
      const tokens = await deps.finishLogin(query, { state, nonce, codeVerifier, startedAt });
      const session = await getSession(cookies);
      // Profil açılamazsa giriş yine geçerlidir. Ana sayfa durumu söyler, tekrar denetir.
      const prepared = await deps.prepareSession(tokens, { cookies, draftId }).catch((error) => {
        logError("profile_open_failed", error);
        return tokens;
      });
      Object.assign(session, prepared);
      await session.save();
      headers.set("location", config.appUrl() + (returnTo ? `${returnTo}?giris=tamam` : "/"));
    } catch (error) {
      logError("login_failed", error);
    }
    return new Response(null, { status: 302, headers });
  }

  // Çıkış yalnızca POST ile ve yalnızca bizim sayfamızdan yapılır. Yoksa başka bir site
  // kullanıcıyı haberi olmadan çıkarabilirdi.
  async function logout(request: Request) {
    if (request.headers.get("origin") !== config.appUrl()) {
      return new Response(null, { status: 403 });
    }
    const headers = new Headers({ location: `${config.appUrl()}/` });
    const session = await getSession(webCookies(request, headers));
    try {
      if (session.refreshToken) await deps.endLogin(session.refreshToken);
    } catch (error) {
      // Keycloak'a ulaşılamasa da kullanıcı bu tarayıcıdan çıkmış olur.
      logError("logout_failed", error);
    }
    session.destroy();
    // 303: tarayıcı ana sayfayı POST ile değil GET ile açar.
    return new Response(null, { status: 303, headers });
  }

  return { login, callback, logout };
}
