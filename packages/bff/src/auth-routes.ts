// Giriş, Keycloak'tan dönüş ve çıkış adreslerinin yaptığı iş. Kuralları ADR 0012'de.
import { type CookieJar, webCookies } from "iron-session";

import type { Config } from "./config";
import type { createKeycloak, LoginOptions } from "./keycloak";
import { logError } from "./log";
import { ProblemError } from "./problem";
import type { createSessions, LoginAttempt, Session } from "./session";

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
    const location = await start(webCookies(request, headers), deps.loginOptions?.(request));
    if (location) headers.set("location", location);
    return new Response(null, { status: 302, headers });
  }

  // Keycloak'ın giriş sayfasının adresi. Keycloak'a ulaşılamazsa undefined.
  async function start(cookies: CookieJar, options?: LoginOptions, isRetry = false) {
    try {
      const { url, attempt } = await deps.startLogin(options);
      const saved = await getLoginAttempt(cookies);
      Object.assign(saved, attempt, { isRetry });
      await saved.save();
      return url.href;
    } catch (error) {
      logError("login_start_failed", error);
      return undefined;
    }
  }

  // Giriş tamamlanamadı, ama kullanıcının yapacağı bir şey de olmayabilir. Üye olan kişi e-postasını
  // yeni sekmede doğrulayınca ilk sekme de Keycloak'tan geri döner ve girişinin süresi dolmuş olur.
  async function recover(
    query: URLSearchParams,
    cookies: CookieJar,
    attempt: Partial<LoginAttempt>,
  ) {
    // Diğer sekme oturumu açtı.
    if ((await getSession(cookies)).accessToken) return `${config.appUrl()}/`;
    // Diğer sekme henüz bitirmedi ya da giriş sayfası uzun süre açık kaldı.
    const isExpired =
      query.get("error") === "temporarily_unavailable" && query.get("state") === attempt.state;
    if (!isExpired || attempt.isRetry) return undefined;
    return start(cookies, attempt.draftId ? { draftId: attempt.draftId } : {}, true);
  }

  // Oturuma yazılacak token'lar. Üyelik bu kişiye kapalıysa null.
  async function prepare(tokens: Session, started: Parameters<Deps["prepareSession"]>[1]) {
    try {
      return await deps.prepareSession(tokens, started);
    } catch (error) {
      if (!(error instanceof ProblemError && error.code === "signup_not_allowed")) {
        // Profil açılamazsa giriş yine geçerlidir. Ana sayfa durumu söyler, tekrar denetir.
        logError("profile_open_failed", error);
        return tokens;
      }
    }
    // Keycloak'taki oturum açık kalsaydı "Giriş yap" başka bir adres sormadan buraya dönerdi.
    await deps
      .endLogin(tokens.refreshToken)
      .catch((error) => logError("rejected_login_not_ended", error));
    return null;
  }

  // Keycloak kullanıcıyı buraya geri yollar. Adresteki kod token'a çevrilip oturuma yazılır.
  async function callback(request: Request) {
    const url = new URL(request.url);
    const headers = new Headers();
    const cookies = webCookies(request, headers);

    const saved = await getLoginAttempt(cookies);
    const attempt = { ...saved };
    const { state, nonce, codeVerifier, startedAt, returnTo, draftId } = attempt;
    saved.destroy(); // Her giriş denemesi bir kez kullanılır, başarısız olsa da.
    headers.set("location", `${config.appUrl()}${returnTo ?? "/"}?giris=hata`);

    try {
      // Bu tarayıcıda başlamamış bir giriş kabul edilmez.
      if (!state || !nonce || !codeVerifier || !startedAt)
        throw new Error("login attempt is missing");
      const tokens = await deps.finishLogin(url.search, {
        state,
        nonce,
        codeVerifier,
        startedAt,
      });
      const session = await getSession(cookies);
      const prepared = await prepare(tokens, { cookies, draftId });
      if (!prepared) {
        headers.set("location", `${config.appUrl()}/?giris=izin-yok`);
        return new Response(null, { status: 302, headers });
      }
      Object.assign(session, prepared);
      await session.save();
      headers.set("location", config.appUrl() + (returnTo ? `${returnTo}?giris=tamam` : "/"));
    } catch (error) {
      // Parolasını yeniden girmesi istenen kişi, girmeden o sayfaya dönemez.
      const location = returnTo ? undefined : await recover(url.searchParams, cookies, attempt);
      if (location) headers.set("location", location);
      else logError("login_failed", error);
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
