import { webCookies } from "iron-session";

import { config } from "@/lib/config";
import { finishLogin } from "@/lib/keycloak";
import { logError } from "@/lib/log";
import { openProfile } from "@/lib/profile";
import { getLoginAttempt, getSession } from "@/lib/session";

// Keycloak kullanıcıyı buraya geri yollar. Adresteki kod token'a çevrilip oturuma yazılır.
export async function GET(request: Request) {
  const headers = new Headers();
  const cookies = webCookies(request, headers);

  const saved = await getLoginAttempt(cookies);
  const { state, nonce, codeVerifier, returnTo } = saved;
  saved.destroy(); // Her giriş denemesi bir kez kullanılır, başarısız olsa da.
  headers.set("location", `${config.webUrl()}${returnTo ?? "/"}?giris=hata`);

  try {
    // Bu tarayıcıda başlamamış bir giriş kabul edilmez.
    if (!state || !nonce || !codeVerifier) throw new Error("login attempt is missing");
    const login = await finishLogin(new URL(request.url).search, { state, nonce, codeVerifier });
    const session = await getSession(cookies);
    // Profil açılamazsa giriş yine geçerlidir. Ana sayfa durumu söyler, tekrar denetir.
    const opened = await openProfile(login).catch((error) => {
      logError("profile_open_failed", error);
      return { session: login };
    });
    Object.assign(session, opened.session);
    await session.save();
    headers.set("location", config.webUrl() + (returnTo ? `${returnTo}?giris=tamam` : "/"));
  } catch (error) {
    logError("login_failed", error);
  }
  return new Response(null, { status: 302, headers });
}
